"""0.3.8: several entrances, the switchboard, a mode that is asked and not guessed, messages outside a call, a report."""

from __future__ import annotations

import copy
import json
import struct
from pathlib import Path

import pytest
from fake_panel import CONFIGURATION, ENTRANCE, OUR_ADDRESS, until
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import async_capture_events
from test_live_sound import _switch
from test_live_view import UNIQUE_ID, _setup, on, panel  # noqa: F401
from test_v036 import _variant

from custom_components.comelit_vip.const import (
    BUS_EVENT,
    CONF_ENTRANCE,
    CONF_LIVE_VIEW,
    DOMAIN,
    MODE_BUILDING,
    PANEL_MESSAGE_TYPES,
)
from custom_components.comelit_vip.diagnostics import async_get_config_entry_diagnostics
from custom_components.comelit_vip.viper.call import TALK_SILENCE
from custom_components.comelit_vip.viper.ctp import FLAG_DATA, OP_VOICE_STATUS, cause_name, encode_logaddr
from custom_components.comelit_vip.viper.discovery import MODEL_NAMES, TESTED_MODELS
from custom_components.comelit_vip.viper.models import PanelConfig
from custom_components.comelit_vip.viper.rtp import parse_rtp_packet

SECOND = "SB900002"
PORTER = "SB800001"
MIC = b"\x2a" * 160


def _books(**books) -> dict:
    """Return the ``vip`` part of a configuration with other address books."""
    vip = copy.deepcopy(CONFIGURATION["vip"])
    vip["user-parameters"].update(books)
    return vip


def _two_entrances() -> dict:
    return _books(
        **{
            "entrance-address-book": [
                {"id": 0, "name": "Entrance", "apt-address": ENTRANCE},
                {"id": 1, "name": "Garden gate", "apt-address": SECOND},
            ]
        }
    )


def _text(path: str) -> str:
    return Path(path).read_text(encoding="utf-8")


def _voice(on_: bool) -> bytes:
    return struct.pack(">H", OP_VOICE_STATUS) + encode_logaddr(OUR_ADDRESS) + bytes((on_, 0))


async def _unload(hass, entry) -> None:
    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()


# ------------------------------------------------------------------ several entrances (#42)
async def test_with_one_entrance_there_is_no_select_and_nothing_changes(hass, on, panel):  # noqa: F811
    hub = on.runtime_data
    assert er.async_get(hass).async_get_entity_id("select", DOMAIN, f"{UNIQUE_ID}_entrance") is None
    assert hub.entrance == ENTRANCE == hub.config.entrance
    await _switch(hass, "on")
    await until(lambda: panel.calls == 1)
    await _switch(hass, "off")
    assert panel.call_targets == [ENTRANCE]


async def test_with_two_entrances_each_can_be_called(hass, panel):  # noqa: F811
    panel.extra_configuration["vip"] = _two_entrances()
    entry = await _setup(hass, panel, **{CONF_LIVE_VIEW: True})
    hub = entry.runtime_data
    select = er.async_get(hass).async_get_entity_id("select", DOMAIN, f"{UNIQUE_ID}_entrance")
    state = hass.states.get(select)
    assert state.state == "Entrance" and state.attributes["options"] == ["Entrance", "Garden gate"]
    assert hub.entrance == ENTRANCE  # the first, as before, until one is chosen

    await hass.services.async_call("select", "select_option", {"entity_id": select, "option": "Garden gate"}, blocking=True)
    await hass.async_block_till_done()
    hub = entry.runtime_data
    assert hub.entrance == SECOND and entry.options[CONF_ENTRANCE] == SECOND
    assert hass.states.get(select).state == "Garden gate"
    await _switch(hass, "on")
    await until(lambda: panel.calls == 1)
    await _switch(hass, "off")
    assert panel.call_targets == [SECOND]

    # An entrance that is named is called whatever is chosen, and one that left the address book is not used.
    hub.entrance_option = "SB999999"
    assert hub.entrance == ENTRANCE
    await _unload(hass, entry)


# ------------------------------------------------------------------ the switchboard (#41)
def test_the_switchboard_address_book_is_read_and_kept():
    config = PanelConfig.from_response(
        {"vip": _books(**{"switchboard-address-book": [{"name": "Porter", "apt-address": PORTER}, {"name": "x"}]})}
    )
    assert config.switchboards == [("Porter", PORTER)] and config.is_switchboard(PORTER)
    assert not config.is_switchboard(ENTRANCE)
    again = PanelConfig.from_response(config.cache())
    assert again.switchboards == [("Porter", PORTER)]
    assert PanelConfig.from_response(CONFIGURATION).switchboards == []


async def test_a_call_from_the_switchboard_is_a_kind_of_its_own(hass, panel, caplog):  # noqa: F811
    panel.extra_configuration["vip"] = _books(**{"switchboard-address-book": [{"name": "Porter", "apt-address": PORTER}]})
    entry = await _setup(hass, panel)
    events = async_capture_events(hass, BUS_EVENT)

    connection = await panel.ring(tag=b"", origin=PORTER)
    await until(lambda: events)
    assert events[0].data["type"] == "switchboard_call" and events[0].data["origin"] == PORTER
    await panel.release(connection)
    await until(lambda: len(events) >= 3)
    assert [event.data["type"] for event in events] == ["switchboard_call", "missed_call", "call_ended"]
    assert events[2].data["call_type"] == "switchboard_call"

    # A call from somewhere else stays an internal call, and its origin is in the log.
    events.clear()
    connection = await panel.ring(tag=b"", origin="SB000077", connection=b"\x77\x0d", call_id=b"\x01\x02\x03\x04")
    await until(lambda: events)
    assert events[0].data["type"] == "internal_call"
    assert "a call that is not from an entrance: origin SB000077" in caplog.text
    await panel.release(connection)
    await until(lambda: len(events) >= 3)
    recent = (await async_get_config_entry_diagnostics(hass, entry))["recent_calls"]
    assert [call["type"] for call in recent] == ["switchboard_call", "internal_call"] and recent[0]["origin"] == PORTER
    await _unload(hass, entry)


# ------------------------------------------------------------------ the mode: asked, not guessed (#43, #45)
async def test_building_from_the_options_refuses_without_asking_the_panel(hass, on, panel):  # noqa: F811
    hub = on.runtime_data
    hub.mode_option = MODE_BUILDING
    with pytest.raises(HomeAssistantError, match=r"the options say .* Building mode \(S3-1 OFF\)"):
        await _switch(hass, "on")
    assert panel.calls == 0


async def test_building_that_is_only_inferred_asks_the_panel_and_reports_its_cause(hass, panel):  # noqa: F811
    panel.extra_configuration["sbc"] = {"pm-always-on": False}
    entry = await _setup(hass, panel, **{CONF_LIVE_VIEW: True})
    hub = entry.runtime_data
    assert hub.mode == MODE_BUILDING and hub.mode_source == "inferred from pm-always-on" and hub.reachability == "around calls"

    panel.refuse_call_cause = 3
    with pytest.raises(HomeAssistantError, match=r"cause 3\): cause 3, meaning not known\. .*pm-always-on off.*Building"):
        await _switch(hass, "on")
    assert panel.calls == 1  # the panel was asked, and it was its answer
    await _unload(hass, entry)


async def test_an_inferred_building_panel_that_accepts_is_called(hass, panel):  # noqa: F811
    panel.extra_configuration["sbc"] = {"pm-always-on": False}
    entry = await _setup(hass, panel, **{CONF_LIVE_VIEW: True})
    await _switch(hass, "on")
    await until(lambda: panel.media_requests >= 2)
    await _switch(hass, "off")
    assert panel.calls == 1 and entry.runtime_data.live_log[-1]["accepted"]
    await _unload(hass, entry)


async def test_the_link_sensors_say_when_the_monitor_can_be_reached(hass, on, panel):  # noqa: F811
    registry = er.async_get(hass)
    always_on = hass.states.get(registry.async_get_entity_id("binary_sensor", DOMAIN, f"{UNIQUE_ID}_always_on"))
    assert (
        always_on.attributes["reachable"] == "always" and always_on.attributes["mode_source"] == "inferred from pm-always-on"
    )
    link = hass.states.get(registry.async_get_entity_id("binary_sensor", DOMAIN, f"{UNIQUE_ID}_connection"))
    assert link.attributes["registration"] == "registered" and link.attributes["registration_failures"] == 0
    hub = on.runtime_data
    hub.pm_always_on = None
    assert hub.reachability == "unknown"
    diagnostics = await async_get_config_entry_diagnostics(hass, on)
    assert diagnostics["monitor_mode"]["pm_always_on"] is None and diagnostics["reachable"] == "unknown"


async def test_a_registration_that_fails_is_counted(hass, on, panel):  # noqa: F811
    hub = on.runtime_data
    hub.session.registered_at = None
    assert await hub._keep_registered() is False
    assert hub.registration_failures == 1


# ------------------------------------------------------------------ how a call ended (#35)
def test_a_cause_in_words():
    assert cause_name(0) == "normal" and cause_name(8) == "busy" and cause_name(10) == "answered elsewhere"
    assert cause_name(3) == "cause 3, meaning not known" and cause_name(None) == "no cause given"


async def test_the_end_of_a_call_has_an_outcome_and_a_reason(hass, on, panel):  # noqa: F811
    events = async_capture_events(hass, BUS_EVENT)
    for number, cause in enumerate((0, 10, 3)):
        connection = await panel.ring(connection=bytes((0x77, number)), call_id=bytes((number,)) * 4)
        await until(lambda: on.runtime_data.session.inbound_call() is not None)
        await panel.release(connection, cause)
        await until(lambda number=number: len([e for e in events if e.data["type"] == "call_ended"]) == number + 1)
    ended = [event.data for event in events if event.data["type"] == "call_ended"]
    assert [(e["outcome"], e["reason"], e["cause"]) for e in ended] == [
        ("missed", "normal", 0),
        ("answered_elsewhere", "answered elsewhere", 10),
        ("missed", "cause 3, meaning not known", 3),
    ]


async def test_the_panels_voice_status_is_noted_and_followed_only_on_request(hass, on, panel):  # noqa: F811
    hub = on.runtime_data
    await _switch(hass, "on")
    await until(lambda: panel.talk_frames)
    call = hub.last_call
    await panel._send_ctp(panel.call_connection, _voice(False), FLAG_DATA)
    await until(lambda: call.panel_voice is False)
    assert not call.panel_muted  # as before: noted, and we go on
    call.talk(MIC)
    await until(lambda: MIC in [parse_rtp_packet(frame).payload for frame in panel.talk_frames])
    await _switch(hass, "off")
    assert hub.live_log[-1]["debug"]["panel_voice"] is False

    _variant(hub, "follow_panel_voice=on")
    panel.talk_frames.clear()
    await _switch(hass, "on")
    await until(lambda: panel.talk_frames)
    call = hub.last_call
    call.talk(MIC * 5)
    call.say(MIC * 5)
    await panel._send_ctp(panel.call_connection, _voice(False), FLAG_DATA)
    await until(lambda: call.panel_muted)
    assert not call._talk_buffer and not call._speech  # what waited is dropped
    call.talk(MIC)
    call.say(MIC)
    assert not call._talk_buffer and not call._speech
    sent = len(panel.talk_frames)
    await until(lambda: len(panel.talk_frames) >= sent + 3)
    assert {parse_rtp_packet(frame).payload for frame in panel.talk_frames[sent:]} == {TALK_SILENCE}

    await panel._send_ctp(panel.call_connection, _voice(True), FLAG_DATA)
    await until(lambda: not call.panel_muted)
    call.talk(MIC)
    await until(lambda: parse_rtp_packet(panel.talk_frames[-1]).payload == MIC)
    await _switch(hass, "off")


# ------------------------------------------------------------------ messages outside a call (#31, #34, #29)
async def test_a_message_outside_a_call_is_an_event_with_its_body(hass, on, panel):  # noqa: F811
    hub = on.runtime_data
    events = async_capture_events(hass, BUS_EVENT)
    registry = er.async_get(hass)
    entity = registry.async_get_entity_id("event", DOMAIN, f"{UNIQUE_ID}_panel_message")
    assert hass.states.get(entity).attributes["event_types"] == PANEL_MESSAGE_TYPES

    for number, opcode in enumerate((0x0035, 0x0086, 0x0087, 0x0050, 0x0099)):
        await panel.knock(opcode, connection=bytes((0x82, 0x22 + number)))
    # And on a connection nobody opened: data, not the start of one.
    await panel._send_ctp(b"\x05\x05", bytes.fromhex("0035") + b"\x01door", FLAG_DATA)
    # A late frame of a call that is gone is none of these.
    await panel._send_ctp(b"\x05\x06", bytes.fromhex("000e00"), FLAG_DATA)
    await panel._send_ctp(b"\x05\x07", bytes.fromhex("00119802000000000000"), FLAG_DATA)
    await until(lambda: hub.session.unsolicited_counts.get("ctp") == 3)
    await until(lambda: len(events) == 6)

    assert [event.data["type"] for event in events] == [
        "door_status",
        "fire_alert",
        "virtual_input",
        "capture",
        "other_message",
        "door_status",
    ]
    first, last = events[0].data, events[-1].data
    assert first["opcode"] == "0x0035" and first["name"] == "door status" and first["body"].startswith("0035")
    assert first["for_us"] is True and first["source"] and events[4].data["name"] == "unknown"
    assert last["body"] == "003501646f6f72"
    assert hub.panel_messages == {"door_status": 2, "fire_alert": 1, "virtual_input": 1, "capture": 1, "other_message": 1}
    state = hass.states.get(entity)
    assert state.attributes["event_type"] == "door_status" and state.attributes["body"] == "003501646f6f72"
    diagnostics = await async_get_config_entry_diagnostics(hass, on)
    assert diagnostics["messages_outside_a_call"]["fire_alert"] == 1
    # What is kept of traffic nobody asked for still has no address in it; it names the message now.
    noted = hub.session.unsolicited
    assert OUR_ADDRESS not in str(list(noted)) and noted[0]["what"].endswith("for us, door status")
    assert panel.calls == 0 and hub.call_state == "idle"  # none of it is a ring


# ------------------------------------------------------------------ the model (#47, #51, #56)
def test_the_model_names_follow_the_app():
    assert MODEL_NAMES["MSVU"] == "6741W Mini hands-free Wi-Fi" and "6701" not in str(MODEL_NAMES)
    assert {"ExBM", "ExBS", "VstE", "VSSE"} <= set(MODEL_NAMES) and frozenset({"MSVF"}) == TESTED_MODELS


async def test_an_untested_model_gets_one_line_in_the_log(hass, on, panel, caplog):  # noqa: F811
    hub = on.runtime_data
    assert hub.model_id == "MSVF" and hub._model_checked  # the fake panel's server-info
    assert "never tested" not in caplog.text

    for model, words in (("MnWi", "6742W Mini ViP Wi-Fi"), ("ZZZZ", "not in the model list")):
        caplog.clear()
        hub.server_info, hub._model_checked = {"model": model}, False
        hub._check_model()
        hub._check_model()
        assert caplog.text.count(f"the panel reports model {model} ({words}), which this integration was never tested on") == 1
    hub.server_info, hub._model_checked = {}, False
    hub._check_model()
    assert hub.model_id is None and not hub._model_checked  # nothing known yet: looked at again later


async def test_the_capability_report_is_written_and_names_no_address(hass, on, panel, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(hass.config, "path", lambda *parts: str(tmp_path.joinpath(*parts)))

    async def _report() -> dict:
        return await hass.services.async_call(DOMAIN, "report_capability", {}, blocking=True, return_response=True)

    before = await _report()
    assert before["last_call"] is None and before["model_id"] == "MSVF" and before["tested_model"] is True
    assert "No call since the start" in _text(before["files"][1])

    await _switch(hass, "on")
    await until(lambda: panel.voice_on)
    await panel._send_ctp(panel.call_connection, bytes.fromhex("00121802c0a801173412"), FLAG_DATA)
    await until(lambda: on.runtime_data.last_call.media_offers)
    await panel.push_audio(b"\x55" * 160)
    await until(lambda: on.runtime_data.last_call.audio_frames == 1)
    await _switch(hass, "off")
    report = await _report()

    call = report["last_call"]
    assert call["kind"] == "call of our own" and call["capabilities_sent"] == "0003490027000000"
    assert call["capabilities_received"] == "000350033b000000" and call["panel_named_a_channel_for_our_sound"] is True
    assert call["media_offers"] == [{"medium": 0x18, "address": "192.168.1.23", "port": 0x1234}]
    assert call["audio_frames"] == 1 and call["video"]["requested"]["width"] == 320
    assert report["mode"] == {"mode": "kit", "source": "inferred from pm-always-on", "pm_always_on": True}
    assert report["address_books"] == {"entrances": 1, "doors": 1, "actuators": 0, "switchboards": 0}
    assert report["registration"]["registered"] is True and report["server_info_keys"]
    written, summary = (_text(path) for path in report["files"])
    assert json.loads(written)["last_call"]["media_offers"] == call["media_offers"]
    assert "Media offer (0x0012): [{'medium': 24" in summary and "sent `0003490027000000`" in summary
    for text in (written, summary):
        assert OUR_ADDRESS not in text and ENTRANCE not in text and "t" * 32 not in text
