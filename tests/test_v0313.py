"""0.3.13: where a call was answered stays on the timeline, after a restart too; takeover in both directions.

Replays HA1 (Terok Nor):
- 2026-12-07 19:54: the wall monitor took the ring; a live view 30 s later had sound, so the
  other station was done, but the holder stayed "elsewhere" for the full 90 s.
- 2026-11-30 10:27: an answer here lost the ring to the wall monitor (cause 10 half a second
  after the answer); the press still looked like it had worked.
- 2026-12-04 21:28 and 21:33: a door release refused as busy during our own live view was
  read as "another station holds a call".
"""

from __future__ import annotations

import pytest
from fake_panel import until
from homeassistant.exceptions import HomeAssistantError
from test_live_view import _entity, _setup, panel  # noqa: F401

from custom_components.comelit_vip.const import CONF_LIVE_VIEW


@pytest.fixture
async def entry(hass, panel, monkeypatch):  # noqa: F811
    monkeypatch.setattr("custom_components.comelit_vip.viper.session.ANSWER_CONFIRM_TIMEOUT", 0.3)
    monkeypatch.setattr("custom_components.comelit_vip.hub.HISTORY_SAVE_DELAY", 0)
    entry = await _setup(hass, panel, **{CONF_LIVE_VIEW: True})
    yield entry
    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()


def _types(hub) -> list[str]:
    return [item["type"] for item in hub.activity.recent]


async def _live(hass, state: str) -> None:
    await hass.services.async_call(
        "switch", f"turn_{state}", {"entity_id": _entity(hass, "switch", "live_view")}, blocking=True
    )


async def test_sound_in_our_live_view_ends_the_other_stations_hold(hass, entry, panel):  # noqa: F811
    hub = entry.runtime_data
    connection = await panel.ring()
    await until(lambda: hub.activity.holder == "ringing")
    await panel.release(connection, 10)  # the wall monitor took it
    await until(lambda: hub.activity.holder == "elsewhere")

    await _live(hass, "on")
    await until(lambda: panel.voice_on)
    assert hub.activity.holder == "elsewhere"  # a picture alone says nothing about the other station
    await panel.push_audio()
    await until(lambda: hub.activity.holder == "live_view")
    taken = hub.activity.recent[-1]
    assert taken["type"] == "taken_over_here" and taken["by"].startswith("the live view switch")
    assert hub.activity.until is None
    await hass.async_block_till_done()
    assert hass.states.get(_entity(hass, "sensor", "call_holder")).state == "live_view"
    assert hass.states.get(_entity(hass, "event", "call_activity")).attributes["event_type"] == "taken_over_here"

    await panel.push_audio(sequence=2, timestamp=320)  # more sound: no second entry
    await _live(hass, "off")
    await until(lambda: "live_view_ended" in _types(hub))
    assert _types(hub).count("taken_over_here") == 1 and hub.activity.holder == "nobody"


async def test_an_answer_that_loses_the_ring_to_another_station_says_so(hass, entry, panel, monkeypatch):  # noqa: F811
    hub = entry.runtime_data
    connection = await panel.ring()
    await until(lambda: hub.activity.holder == "ringing")
    answer = hub.session.answer

    async def _answer_and_lose(conn) -> None:
        await answer(conn)
        await panel.release(connection, 10)  # the wall monitor, in the same second
        await until(lambda: conn.ended.is_set())

    monkeypatch.setattr(hub.session, "answer", _answer_and_lose)
    with pytest.raises(HomeAssistantError, match="another station took it"):
        await hass.services.async_call("button", "press", {"entity_id": _entity(hass, "button", "answer")}, blocking=True)
    await until(lambda: "action_failed" in _types(hub))
    assert "answered" not in _types(hub) and "answered_elsewhere" in _types(hub)
    assert hub.activity.holder == "elsewhere"
    assert hub.call_log[-1]["answered_here"] is False and hub.call_log[-1]["cause"] == 10


async def test_busy_during_our_own_live_view_says_nothing_about_others(hass, entry, panel):  # noqa: F811
    hub = entry.runtime_data
    await _live(hass, "on")
    await until(lambda: hub.activity.holder == "live_view")
    hub.activity.holder = "nobody"  # the worst case: the holder alone would let busy through
    hub.activity.note({"type": "door_released", "ok": False, "by_name": "Max", "error": "busy (cause 8)"})
    assert _types(hub)[-1] == "door_refused" and hub.activity.holder == "nobody"
    await _live(hass, "off")


async def test_the_timeline_survives_a_restart(hass, entry, panel):  # noqa: F811
    hub = entry.runtime_data
    connection = await panel.ring()
    await until(lambda: hub.activity.holder == "ringing")
    await panel.release(connection, 10)
    await until(lambda: "answered_elsewhere" in _types(hub))
    before = list(hub.activity.recent)
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()

    hub = entry.runtime_data
    assert list(hub.activity.recent) == before
    recent = hass.states.get(_entity(hass, "sensor", "call_holder")).attributes["recent"]
    assert [item["type"] for item in recent[:2]] == ["answered_elsewhere", "ring"]

    await hub.async_clear_history()
    assert not hub.activity.recent
