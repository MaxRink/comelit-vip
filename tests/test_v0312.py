"""0.3.12: who holds the call, and a timeline of everything that happens to it.

The sequences replay the rings of 2026-12-04 at 21:27 and 21:35 (local time)
on HA1: a ring taken at the wall monitor, then a live view from Home Assistant
that had a picture and no sound; and a ring answered in Home Assistant.
"""

from __future__ import annotations

import asyncio

import pytest
from fake_panel import until
from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError
from test_live_view import _entity, _setup, panel  # noqa: F401

from custom_components.comelit_vip import activity as activity_module
from custom_components.comelit_vip.activity import ACTIVITY_TYPES, HOLDERS, CallActivity
from custom_components.comelit_vip.const import ACTIVITY_EVENT, CONF_LIVE_VIEW


@pytest.fixture
async def entry(hass, panel, monkeypatch):  # noqa: F811
    monkeypatch.setattr("custom_components.comelit_vip.hub.NO_SOUND_AFTER", 0.3)
    monkeypatch.setattr("custom_components.comelit_vip.viper.session.ANSWER_CONFIRM_TIMEOUT", 0.3)
    entry = await _setup(hass, panel, **{CONF_LIVE_VIEW: True})
    yield entry
    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()


def _bus(hass) -> list[dict]:
    seen: list[dict] = []

    @callback
    def _keep(event) -> None:
        seen.append(dict(event.data))

    hass.bus.async_listen(ACTIVITY_EVENT, _keep)
    return seen


def _types(hub) -> list[str]:
    return [item["type"] for item in hub.activity.recent]


async def _press(hass, key: str) -> None:
    await hass.services.async_call("button", "press", {"entity_id": _entity(hass, "button", key)}, blocking=True)


async def test_a_ring_taken_at_the_wall_monitor_then_a_live_view_without_sound(hass, entry, panel):  # noqa: F811
    hub = entry.runtime_data
    bus = _bus(hass)
    holder = _entity(hass, "sensor", "call_holder")
    connection = await panel.ring()
    await until(lambda: hub.activity.holder == "ringing")
    assert hass.states.get(holder).state == "ringing"

    await panel.release(connection, 10)  # the wall monitor took it
    await until(lambda: hub.activity.holder == "elsewhere")
    await hass.async_block_till_done()
    state = hass.states.get(holder)
    assert state.state == "elsewhere" and state.attributes["until"]

    # Home Assistant starts a live view while the wall monitor talks: picture, but no sound comes.
    await hass.services.async_call("switch", "turn_on", {"entity_id": _entity(hass, "switch", "live_view")}, blocking=True)
    await until(lambda: "no_sound" in _types(hub), passes=800)
    started = next(item for item in hub.activity.recent if item["type"] == "live_view_started")
    assert "another station holds the entrance" in started["reason"]
    no_sound = next(item for item in hub.activity.recent if item["type"] == "no_sound")
    assert no_sound["reason"] == "another station holds the entrance's sound"
    assert hub.activity.holder == "elsewhere"  # the live view did not take the call from the other station
    assert any(event["type"] == "no_sound" for event in bus)
    await hass.services.async_call("switch", "turn_off", {"entity_id": _entity(hass, "switch", "live_view")}, blocking=True)
    await until(lambda: "live_view_ended" in _types(hub))
    assert _types(hub)[:2] == ["ring", "answered_elsewhere"]
    # The timeline is on the holder sensor, newest first, and each entry went through the event entity.
    await hass.async_block_till_done()
    recent = hass.states.get(holder).attributes["recent"]
    assert recent[0]["type"] == "live_view_ended" and recent[-1]["type"] == "ring"
    activity = hass.states.get(_entity(hass, "event", "call_activity"))
    assert activity.attributes["event_type"] == "live_view_ended"


async def test_a_ring_answered_here_then_taken_over(hass, entry, panel):  # noqa: F811
    hub = entry.runtime_data
    connection = await panel.ring()
    await until(lambda: hub.activity.holder == "ringing")
    await _press(hass, "answer")
    await until(lambda: hub.activity.holder == "home_assistant")
    answered = next(item for item in hub.activity.recent if item["type"] == "answered")
    assert answered["by"].startswith("the answer button")

    await panel.release(connection, 10)
    await until(lambda: "taken_over" in _types(hub))
    assert hub.activity.holder == "elsewhere"
    assert hub.activity.recent[-1]["holder"] == "elsewhere"


async def test_hung_up_here_and_at_the_other_side(hass, entry, panel):  # noqa: F811
    hub = entry.runtime_data
    bus = _bus(hass)
    await panel.ring()
    await until(lambda: hub.activity.holder == "ringing")
    await hub.async_answer(by="test")
    await _press(hass, "hang_up")
    await until(lambda: "hung_up" in _types(hub))
    hung = hub.activity.recent[-1]
    assert hung["side"] == "home_assistant" and hung["by"].startswith("the hang-up button")
    assert hub.activity.holder == "nobody"
    assert any(event["type"] == "hung_up" for event in bus)

    connection = await panel.ring()
    await until(lambda: hub.activity.holder == "ringing")
    await hub.async_answer(by="test")
    await panel.release(connection, 0)  # the visitor's side, or the panel, ended it
    await until(lambda: _types(hub).count("hung_up") == 2)
    assert hub.activity.recent[-1]["side"] == "other"


async def test_an_unanswered_ring_ended_early_or_missed(hass, entry, panel):  # noqa: F811
    hub = entry.runtime_data
    connection = await panel.ring()
    await until(lambda: hub.activity.holder == "ringing")
    await panel.release(connection, 0)  # after a few seconds: somebody ended it
    await until(lambda: "ended_elsewhere" in _types(hub))
    assert hub.activity.holder == "nobody"

    hub.activity.note({"type": "call_ended", "call_type": "ring", "answered": False, "cause": None, "duration": 120})
    assert _types(hub)[-1] == "missed"


async def test_a_failed_command_is_on_the_timeline(hass, entry):
    hub = entry.runtime_data
    with pytest.raises(HomeAssistantError):
        await _press(hass, "answer")  # nobody rings
    failed = hub.activity.recent[-1]
    assert failed["type"] == "action_failed" and failed["action"] == "answer" and "nobody is ringing" in failed["reason"]


async def test_door_releases_and_a_busy_panel(hass, entry):
    hub = entry.runtime_data
    hub.activity.note({"type": "door_released", "ok": True, "by_name": "Max", "target": "Entrance lock", "path": "idle"})
    assert _types(hub)[-1] == "door_opened" and hub.activity.holder == "nobody"
    hub.activity.note(
        {"type": "door_released", "ok": False, "by_name": "Max", "error": "the panel is busy with a call (cause 8)"}
    )
    assert _types(hub)[-1] == "door_refused"
    assert hub.activity.holder == "elsewhere"  # busy, and not with us
    hub.activity.note({"type": "open_door_request", "source": "SB000002"})
    assert hub.activity.recent[-1] == {**hub.activity.recent[-1], "type": "door_elsewhere", "message": "open_door_request"}


async def test_another_station_is_taken_to_hang_up_after_a_while(hass, entry, monkeypatch):
    monkeypatch.setattr(activity_module, "ELSEWHERE_HOLD", 0.2)
    hub = entry.runtime_data
    hub.activity.note({"type": "answered_elsewhere", "ring_id": "r1"})
    assert hub.activity.holder == "elsewhere"
    await asyncio.sleep(0.4)
    await hass.async_block_till_done()
    assert hub.activity.holder == "nobody"


def test_every_type_and_holder_is_translated():
    import json
    from pathlib import Path

    base = Path(__file__).parent.parent / "custom_components" / "comelit_vip"
    for file in ("strings.json", "translations/de.json", "translations/it.json"):
        strings = json.loads((base / file).read_text(encoding="utf-8"))["entity"]
        assert set(strings["sensor"]["call_holder"]["state"]) == set(HOLDERS)
        assert set(strings["event"]["call_activity"]["state_attributes"]["event_type"]["state"]) == set(ACTIVITY_TYPES)
    assert CallActivity.__doc__
