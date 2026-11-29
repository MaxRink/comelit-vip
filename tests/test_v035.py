"""0.3.5: the length of a live view that is up, the pause that follows the panel, key frames on request, timing."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime

import pytest
from fake_panel import ENTRANCE, until
from homeassistant.exceptions import HomeAssistantError
from options_form import grouped
from test_live_switch import _entity, _turn
from test_live_view import on, panel  # noqa: F401
from test_relay import relay, talk  # noqa: F401

from custom_components.comelit_vip import hub as hub_module
from custom_components.comelit_vip.const import (
    CONF_CALL_COOLDOWN_MIN,
    CONF_LIVE_VIEW,
    CONF_RTSP_PORT,
    CONF_TRANSCRIPT_VAD,
    CONF_VIDEO_KEY_SECONDS,
)
from custom_components.comelit_vip.viper.call import VideoCall
from custom_components.comelit_vip.viper.ctp import CAUSE_BUSY
from custom_components.comelit_vip.viper.rtsp import RelayClosedError


async def _slide(hass, value: float) -> None:
    number = _entity(hass, "number", "live_view_timeout")
    await hass.services.async_call("number", "set_value", {"entity_id": number, "value": value}, blocking=True)


def _ends_in(hass) -> float:
    """Return the seconds from now to what the sensor of the end shows."""
    state = hass.states.get(_entity(hass, "sensor", "live_until"))
    return (datetime.fromisoformat(state.state) - datetime.now().astimezone()).total_seconds()


# ---------------------------------------------------------------------- the slider and a live view that is up
async def test_the_slider_shortens_a_live_view_that_is_up(hass, on, panel):  # noqa: F811
    hub = on.runtime_data
    await _turn(hass, "on")
    await panel.push_video(b"\x65picture", payload_type=99)
    assert 25 < _ends_in(hass) <= 30

    await _slide(hass, 10)

    # The end is the start plus the new value, and the sensor and the switch say so at once.
    assert 5 < _ends_in(hass) <= 10
    switch = hass.states.get(_entity(hass, "switch", "live_view"))
    assert switch.state == "on" and 5 <= switch.attributes["remaining_seconds"] <= 10
    assert 5 < hub._live_timer.when() - hass.loop.time() <= 10

    # A value below the time it has been up ends it now.
    hub._live["opened"] -= 12
    await _slide(hass, 10)
    await until(lambda: hass.states.get(_entity(hass, "switch", "live_view")).state == "off")
    assert hub.live_log[-1]["ended_by"] == "the limit of 10 s"


async def test_the_slider_extends_a_live_view_within_one_call(hass, on, panel):  # noqa: F811
    hub = on.runtime_data
    await _turn(hass, "on")
    await panel.push_video(b"\x65picture", payload_type=99)

    await _slide(hass, 40)

    assert 35 < _ends_in(hass) <= 40
    assert 35 < hub._live_timer.when() - hass.loop.time() <= 40
    attributes = hass.states.get(_entity(hass, "sensor", "live_until")).attributes
    assert attributes["requested_seconds"] == 40 and attributes["granted_seconds"] == 40
    assert attributes["limited_by"] is None
    await _turn(hass, "off")


async def test_beyond_one_call_the_end_is_capped_and_says_why(hass, on, panel):  # noqa: F811
    """One call carries what the bus guard allows a minute, 45 s. The panel takes no second call beside it."""
    hub = on.runtime_data
    await _turn(hass, "on")
    await panel.push_video(b"\x65picture", payload_type=99)

    await _slide(hass, 120)

    assert 40 < _ends_in(hass) <= 45
    assert 40 < hub._live_timer.when() - hass.loop.time() <= 45
    for entity in (_entity(hass, "sensor", "live_until"), _entity(hass, "switch", "live_view")):
        attributes = hass.states.get(entity).attributes
        assert attributes["requested_seconds"] == 120 and attributes["granted_seconds"] == 45
        assert "45 s" in attributes["limited_by"] and "bus guard" in attributes["limited_by"]
    assert panel.calls == 1  # no second call was tried
    await _turn(hass, "off")
    await until(lambda: panel.call_releases == [0])
    assert hub.live_log[-1]["ended_by"] == "switched off"


async def test_the_slider_without_a_live_view_only_sets_the_next_one(hass, on, panel):  # noqa: F811
    hub = on.runtime_data

    await _slide(hass, 60)

    assert hub.live_view_seconds == 60 and hub._live is None and hub._live_timer is None
    assert panel.calls == 0
    sensor = hass.states.get(_entity(hass, "sensor", "live_until"))
    assert sensor.state == "unknown"
    assert sensor.attributes["requested_seconds"] == 60 and sensor.attributes["granted_seconds"] == 45
    assert hass.states.get(_entity(hass, "switch", "live_view")).attributes["timeout"] == 60

    await _slide(hass, 20)
    await _turn(hass, "on")
    assert 15 < _ends_in(hass) <= 20
    assert hass.states.get(_entity(hass, "sensor", "live_until")).attributes["limited_by"] is None
    await _turn(hass, "off")


# ---------------------------------------------------------------------- the pause after a call of our own
async def test_the_pause_ends_soon_after_the_panel_closed_the_call(hass, on, panel):  # noqa: F811
    """A 6741W closes its side 0.3 s after our release. Up to 0.3.4 the next live view waited 20 s all the same."""
    hub = on.runtime_data
    hub.call_cooldown = 20
    panel.teardown_frames = True  # the request to stop the sound, then the panel's own end of the call
    await _turn(hass, "on")
    await panel.push_video(b"\x65picture", payload_type=99)
    await _turn(hass, "off")
    await until(lambda: hub.session.late_frames == 2)

    left = hub._cooldown_until - hass.loop.time()
    assert 4 < left <= 5  # the default: five seconds after the panel's last frame, not twenty
    sensor = hass.states.get(_entity(hass, "sensor", "cooldown_ends"))
    assert sensor.attributes["ends_by"] == "the panel closed the call"
    assert 4 <= hass.states.get(_entity(hass, "switch", "live_view")).attributes["cooldown_seconds"] <= 5
    with pytest.raises(HomeAssistantError, match="possible again in 5 s"):
        await _turn(hass, "on")  # and not before

    hub.call_cooldown_min = 0.2
    hub._on_late_frame(True)  # the panel repeats its end of the call: the pause runs from there again
    assert 4 < hub._cooldown_until - hass.loop.time() <= 5
    hub._cooldown_until = hass.loop.time() + 0.1
    await asyncio.sleep(0.15)
    await _turn(hass, "on")
    assert panel.calls == 2
    await _turn(hass, "off")


async def test_without_the_panels_close_the_whole_pause_holds(hass, on, panel):  # noqa: F811
    hub = on.runtime_data
    hub.call_cooldown = 20
    await _turn(hass, "on")
    await panel.push_video(b"\x65picture", payload_type=99)
    await _turn(hass, "off")
    await until(lambda: panel.call_releases == [0])
    assert 19 < hub._cooldown_until - hass.loop.time() <= 20
    assert "fixed pause" in hass.states.get(_entity(hass, "sensor", "cooldown_ends")).attributes["ends_by"]

    # A frame that is not the panel's close puts nothing forward; and with the option at 0 the close does not either.
    hub._on_late_frame(False)
    hub.call_cooldown_min = 0
    hub._on_late_frame(True)
    assert 19 < hub._cooldown_until - hass.loop.time() <= 20


async def _one_call_then_idle(hass, hub, panel) -> None:  # noqa: F811
    hub.call_cooldown = 0.05
    await _turn(hass, "on")
    await panel.push_video(b"\x65picture", payload_type=99)
    await _turn(hass, "off")
    await until(lambda: panel.call_releases == [0] and hub.cooldown_ends is None, passes=800)


async def test_busy_right_after_our_own_call_is_tried_again_inside_the_switch_on(hass, on, panel, monkeypatch):  # noqa: F811
    hub = on.runtime_data
    monkeypatch.setattr(hub_module, "BUSY_RETRY", (0.05, 0.05))
    await _one_call_then_idle(hass, hub, panel)
    panel.refuse_call_cause = CAUSE_BUSY

    async def _free_after_one_refusal() -> None:
        await until(lambda: panel.calls == 2)
        panel.refuse_call_cause = None

    freeing = asyncio.create_task(_free_after_one_refusal())
    await _turn(hass, "on")  # no error: the second try was taken
    await freeing

    assert panel.calls == 3 and hass.states.get(_entity(hass, "switch", "live_view")).state == "on"
    assert hub.relay.guard.trips == 0 and hub.busy_retries == 1
    assert 25 < _ends_in(hass) <= 30  # the wait was not taken from the live view
    await panel.push_video(b"\x65picture", payload_type=99)
    await _turn(hass, "off")
    await until(lambda: len(panel.call_releases) == 2)
    assert hub.live_log[-1]["busy_retries"] == 1


async def test_busy_three_times_is_refused_in_words_and_is_no_strike(hass, on, panel, monkeypatch):  # noqa: F811
    hub = on.runtime_data
    monkeypatch.setattr(hub_module, "BUSY_RETRY", (0.05, 0.05))
    await _one_call_then_idle(hass, hub, panel)
    panel.refuse_call_cause = CAUSE_BUSY

    with pytest.raises(HomeAssistantError, match="busy"):
        await _turn(hass, "on")

    assert panel.calls == 1 + 3  # the first try and two more, then no more
    assert hub.relay.guard.trips == 0 and hub.relay.holds == 0
    assert hass.states.get(_entity(hass, "switch", "live_view")).state == "off"

    # Long after any call of ours, busy is somebody else's call: one try, and it counts.
    hub._teardown_until = hub._cooldown_until = 0.0
    with pytest.raises(HomeAssistantError, match="busy"):
        await _turn(hass, "on")
    assert panel.calls == 1 + 3 + 1 and hub.relay.guard.trips == 1


# ---------------------------------------------------------------------- the first picture
async def test_key_frames_are_asked_for_on_a_schedule_if_wanted(hass, on, panel):  # noqa: F811
    session = on.runtime_data.session
    call = VideoCall(session, ENTRANCE, key_seconds=1)
    await call.open()
    assert call.video_requests == 1
    await until(lambda: call.video_requests == 2, passes=400)  # one second on
    assert call.video_report()["video_requests"] == 2
    await call.close()
    assert call._keyer is None

    plain = VideoCall(session, ENTRANCE)
    await plain.open()
    assert plain._keyer is None  # by default the panel is left alone
    await plain.close()


async def test_the_call_log_tells_our_part_of_the_wait_from_the_panels(hass, on, panel):  # noqa: F811
    hub = on.runtime_data
    await _turn(hass, "on")
    await panel.push_video(b"\x41not a key frame", sequence=1, payload_type=99)
    await asyncio.sleep(0.05)
    await panel.push_video(b"\x65picture", sequence=2, payload_type=99)
    await until(lambda: hub.last_call.first_video_at is not None)
    await _turn(hass, "off")
    await until(lambda: panel.call_releases == [0])

    entry = hub.live_log[-1]
    assert 0 <= entry["answer_ms"] <= entry["video_request_ms"] <= entry["first_video_packet_ms"]
    assert entry["first_video_packet_ms"] + 40 <= entry["first_video_ms"]  # the wait for the key frame, apart
    assert entry["video"]["dropped_until_key_frame"] == 1 and entry["video"]["video_requests"] >= 1
    assert entry["first_audio_ms"] is None and entry["busy_retries"] == 0


async def test_options_reach_the_hub(hass, on, panel):  # noqa: F811
    flow = await hass.config_entries.options.async_init(on.entry_id)
    wanted = {
        CONF_LIVE_VIEW: True,
        CONF_RTSP_PORT: 18997,
        CONF_VIDEO_KEY_SECONDS: 2,
        CONF_CALL_COOLDOWN_MIN: 8,
        CONF_TRANSCRIPT_VAD: False,
    }
    result = await hass.config_entries.options.async_configure(flow["flow_id"], grouped(wanted))
    assert result["type"] == "create_entry"
    await hass.async_block_till_done()  # the new port reloads the entry

    hub = on.runtime_data
    assert hub._video_request()["key_seconds"] == 2 and hub.call_cooldown_min == 8
    assert hub.transcript.use_vad is False
    hub.transcript.enabled = True
    hub.transcript.feed(b"\xd5" * 160)
    assert hub.transcript.detector == "energy"  # switched off, the detector is not even loaded


# ---------------------------------------------------------------------- refused viewers
async def test_refused_viewers_do_not_pile_up(socket_enabled, talk, caplog):  # noqa: F811
    """A card that is refused tries again every second, with a new connection each time."""
    from custom_components.comelit_vip.viper.rtsp import RtspRelay

    async def _refuse(target):
        raise RelayClosedError("no live view was started")

    server = RtspRelay(_refuse, port=0)
    await server.start()
    server.port = server._server.sockets[0].getsockname()[1]
    try:
        with caplog.at_level(logging.DEBUG, logger="custom_components.comelit_vip.viper.rtsp"):
            for _ in range(5):
                client = await talk(server)
                code, _headers, _body = await client.request("DESCRIBE")
                assert code == 503
                # The client does not hang up, as one that waits for better times: the relay does.
                assert await asyncio.wait_for(client.reader.read(1), 2) == b""
        await until(lambda: len(server._clients) == 0)
        assert "for 5 client(s)" not in caplog.text
    finally:
        await server.stop()
