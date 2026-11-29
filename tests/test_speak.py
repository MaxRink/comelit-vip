"""Saying something at the entrance: text through TTS, a sound, or a quick reply. Only inside a ring's call."""

from __future__ import annotations

import asyncio

import pytest
from fake_panel import FakePanel, until
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.comelit_vip.const import (
    CONF_PREVIEW_ON_RING,
    CONF_QUICK_REPLIES,
    CONF_RTSP_PORT,
    CONF_SPEAK_AUTO_ANSWER,
    CONF_TALK_GAIN,
    CONF_TOKEN,
    DEFAULT_QUICK_REPLIES,
    DOMAIN,
)
from custom_components.comelit_vip.viper.call import TALK_SILENCE
from custom_components.comelit_vip.viper.rtp import parse_rtp_packet
from custom_components.comelit_vip.viper.session import ViperError

UNIQUE_ID = "aa:bb:cc:dd:ee:ff"
SPEECH = bytes(range(1, 161)) * 10  # 200 ms


@pytest.fixture
async def panel(socket_enabled, monkeypatch):
    monkeypatch.setattr("custom_components.comelit_vip.hub.async_discover", _no_discovery)
    monkeypatch.setattr("custom_components.comelit_vip.hub.RING_SNAPSHOT_DELAY", 0.02)
    monkeypatch.setattr("custom_components.comelit_vip.hub.RING_VIEW_GRACE", 0.05)
    monkeypatch.setattr("custom_components.comelit_vip.hub.ANSWER_VIEW_GRACE", 0.05)
    monkeypatch.setattr("custom_components.comelit_vip.viper.session.ANSWER_CONFIRM_TIMEOUT", 0.3)
    panel = FakePanel()
    await panel.start()
    try:
        yield panel
    finally:
        await panel.stop()


async def _setup(hass, panel, **options):
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=2,
        unique_id=UNIQUE_ID,
        data={CONF_HOST: panel.host, CONF_PORT: panel.port, CONF_TOKEN: "t" * 32},
        options={CONF_RTSP_PORT: 0, **options},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    rendered: list[tuple] = []

    async def _render(text, media, engine, language):
        rendered.append((text, media, engine, language))
        return SPEECH

    entry.runtime_data._render_speech = _render
    entry.rendered = rendered
    return entry


@pytest.fixture
async def entry(hass, panel):
    entry = await _setup(hass, panel)
    yield entry
    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()


def _spoken(panel) -> bytes:
    return b"".join(packet.payload for packet in map(parse_rtp_packet, panel.talk_frames) if packet.payload != TALK_SILENCE)


async def _ringing(hub, panel, **ring):
    await panel.ring(**ring)
    await until(lambda: hub.session.inbound_call() is not None)


async def test_speak_during_a_ring_answers_and_says_it(hass, entry, panel):
    hub = entry.runtime_data
    await _ringing(hub, panel)

    result = await hass.services.async_call(
        DOMAIN, "speak", {"text": "Ich komme gleich."}, blocking=True, return_response=True
    )
    await until(lambda: _spoken(panel) == SPEECH)

    assert panel.answered
    assert result["answered"] is True and result["complete"] is True
    assert result["seconds"] == 0.2
    assert entry.rendered == [("Ich komme gleich.", None, None, None)]
    assert panel.calls == 0  # never a call of our own
    assert panel.voice_refused == 0 and panel.empty_data_frames == 0


async def test_speech_is_whole_sentences_not_cut_to_the_microphone_buffer(hass, entry, panel):
    hub = entry.runtime_data
    long = bytes(range(1, 161)) * 100  # two seconds; the microphone buffer holds 0.8

    async def _render(text, media, engine, language):
        return long

    hub._render_speech = _render
    await _ringing(hub, panel)

    await hub.async_speak("lang")

    assert _spoken(panel) == long


async def test_speak_in_an_answered_call_does_not_answer_again(hass, entry, panel):
    hub = entry.runtime_data
    await _ringing(hub, panel)
    await hub.async_answer()

    result = await hub.async_speak("Einen Moment bitte.")

    assert result["answered"] is False
    assert _spoken(panel) == SPEECH
    assert panel.hangups == 0


async def test_speak_after_a_door_press_opens_the_sound_of_the_preview(hass, entry, panel, monkeypatch):
    monkeypatch.setattr("custom_components.comelit_vip.hub.IN_RING_HANGUP_DELAY", 5.0)
    monkeypatch.setattr("custom_components.comelit_vip.viper.session.IN_CALL_OPEN_WAIT", 0.05)
    hub = entry.runtime_data
    await _ringing(hub, panel)
    await hub.async_open(hub.config.doors[0])

    await hub.async_speak("Bitte eintreten.")

    assert _spoken(panel) == SPEECH


async def test_without_a_ring_nothing_is_said_and_nothing_is_called(hass, entry, panel):
    with pytest.raises(HomeAssistantError, match="nobody is ringing"):
        await hass.services.async_call(DOMAIN, "speak", {"text": "Hallo"}, blocking=True)

    assert entry.rendered == []
    assert panel.calls == 0


async def test_floor_call_is_not_spoken_to(hass, entry, panel):
    hub = entry.runtime_data
    await _ringing(hub, panel, tag=b"FF")

    with pytest.raises(ViperError, match="not a call from an entrance"):
        await hub.async_speak("Hallo")


async def test_speak_refuses_an_unanswered_ring_when_the_option_says_so(hass, panel):
    entry = await _setup(hass, panel, **{CONF_SPEAK_AUTO_ANSWER: False})
    try:
        hub = entry.runtime_data
        await _ringing(hub, panel)

        with pytest.raises(ViperError, match="has not been answered"):
            await hub.async_speak("Hallo")
        assert not panel.answered

        await hub.async_answer()
        await hub.async_speak("Hallo")
        assert _spoken(panel) == SPEECH
    finally:
        await hass.config_entries.async_unload(entry.entry_id)
        await hass.async_block_till_done()


async def test_call_ending_cuts_the_speech_short(hass, entry, panel):
    hub = entry.runtime_data

    async def _render(text, media, engine, language):
        return bytes(160) * 250  # five seconds

    hub._render_speech = _render
    await _ringing(hub, panel)
    connection = panel.ring_connection

    speaking = asyncio.create_task(hub.async_speak("lang"))
    await until(lambda: len(panel.talk_frames) > 5)
    await panel.release(connection)
    result = await asyncio.wait_for(speaking, 3)

    assert result["complete"] is False


async def test_quick_reply_by_number_text_and_button(hass, entry, panel):
    hub = entry.runtime_data
    await _ringing(hub, panel)

    await hass.services.async_call(DOMAIN, "quick_reply", {"reply": 2}, blocking=True)
    await hass.services.async_call(DOMAIN, "quick_reply", {"reply": "einen moment bitte."}, blocking=True)
    button = er.async_get(hass).async_get_entity_id("button", DOMAIN, f"{UNIQUE_ID}_quick_reply_1")
    await hass.services.async_call("button", "press", {"entity_id": button}, blocking=True)

    assert [item[0] for item in entry.rendered] == [
        DEFAULT_QUICK_REPLIES[1],
        DEFAULT_QUICK_REPLIES[2],
        DEFAULT_QUICK_REPLIES[0],
    ]
    assert hass.states.get(button).attributes["text"] == DEFAULT_QUICK_REPLIES[0]
    with pytest.raises(HomeAssistantError, match="no quick reply 9"):
        await hass.services.async_call(DOMAIN, "quick_reply", {"reply": 9}, blocking=True)
    with pytest.raises(HomeAssistantError, match="not one of the quick replies"):
        await hass.services.async_call(DOMAIN, "quick_reply", {"reply": "Geh weg"}, blocking=True)


async def test_quick_reply_button_outside_a_ring_says_why(hass, entry):
    button = er.async_get(hass).async_get_entity_id("button", DOMAIN, f"{UNIQUE_ID}_quick_reply_1")

    with pytest.raises(HomeAssistantError, match="nobody is ringing"):
        await hass.services.async_call("button", "press", {"entity_id": button}, blocking=True)


async def test_quick_replies_come_from_the_options_and_removed_ones_lose_their_button(hass, panel):
    entry = await _setup(hass, panel)
    registry = er.async_get(hass)
    assert registry.async_get_entity_id("button", DOMAIN, f"{UNIQUE_ID}_quick_reply_3") is not None

    hass.config_entries.async_update_entry(entry, options={**entry.options, CONF_QUICK_REPLIES: "Ja.\n\n  Nein.  \n"})
    await hass.async_block_till_done()

    try:
        assert entry.runtime_data.quick_replies == ["Ja.", "Nein."]
        assert registry.async_get_entity_id("button", DOMAIN, f"{UNIQUE_ID}_quick_reply_2") is not None
        assert registry.async_get_entity_id("button", DOMAIN, f"{UNIQUE_ID}_quick_reply_3") is None
    finally:
        await hass.config_entries.async_unload(entry.entry_id)
        await hass.async_block_till_done()


async def test_answer_and_hangup_actions(hass, entry, panel):
    hub = entry.runtime_data
    with pytest.raises(HomeAssistantError, match="nobody is ringing"):
        await hass.services.async_call(DOMAIN, "answer", {}, blocking=True)
    await _ringing(hub, panel)

    await hass.services.async_call(DOMAIN, "answer", {"entry_id": entry.entry_id}, blocking=True)
    assert panel.answered

    await hass.services.async_call(DOMAIN, "hangup", {}, blocking=True)
    await until(lambda: panel.hangups == 1)


async def test_text_goes_through_tts_and_ffmpeg_to_alaw(hass, panel, monkeypatch):
    entry = await _setup(hass, panel, **{CONF_TALK_GAIN: 150, CONF_PREVIEW_ON_RING: False})
    try:
        hub = entry.runtime_data
        del hub._render_speech  # the real one
        asked, ran = [], []

        def _id(hass, message, engine=None, language=None, options=None, cache=None):
            asked.append((message, engine, language))
            return "media-source://tts/x"

        async def _audio(hass, media_id):
            return "mp3", b"mp3 bytes"

        async def _ffmpeg(args, *, timeout, capture, stdin=None):
            ran.append((list(args), stdin))
            return 0, b"alaw", b""

        monkeypatch.setattr("homeassistant.components.tts.generate_media_source_id", _id)
        monkeypatch.setattr("homeassistant.components.tts.async_get_media_source_audio", _audio)
        hub._run_ffmpeg = _ffmpeg

        assert await hub._render_speech("Hallo", None, "tts.piper", None) == b"alaw"

        assert asked == [("Hallo", "tts.piper", "de")]
        args, stdin = ran[0]
        assert stdin == b"mp3 bytes" and args[args.index("-i") + 1] == "pipe:0"
        assert args[args.index("-af") + 1] == "volume=1.50"
        assert args[-7:] == ["-ar", "8000", "-ac", "1", "-f", "alaw", "pipe:1"]

        with pytest.raises(ViperError, match="nothing to say"):
            await hub._render_speech(None, None, None, None)
        with pytest.raises(ViperError, match="not in a media folder"):
            await hub._render_speech(None, "/etc/passwd", None, None)

        async def _broken(args, *, timeout, capture, stdin=None):
            return 1, b"", b"Invalid data found"

        hub._run_ffmpeg = _broken
        with pytest.raises(ViperError, match="Invalid data"):
            await hub._render_speech("Hallo", None, None, None)
    finally:
        await hass.config_entries.async_unload(entry.entry_id)
        await hass.async_block_till_done()


async def _no_discovery(host: str, **kwargs) -> None:
    return None
