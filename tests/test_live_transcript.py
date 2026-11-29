"""The live transcript: utterances of the visitor as text, soon after they end. Opt-in, local, and never in a log."""

from __future__ import annotations

import asyncio
import logging
import random
import struct
from pathlib import Path

import audioop
import pytest
from fake_panel import until
from homeassistant.components import stt
from homeassistant.core import callback
from homeassistant.helpers import entity_registry as er
from options_form import grouped
from test_speak import UNIQUE_ID, _ringing, entry, panel  # noqa: F401

from custom_components.comelit_vip import transcript
from custom_components.comelit_vip.const import (
    BUS_EVENT,
    CONF_LIVE_TRANSCRIPT,
    CONF_RTSP_PORT,
    CONF_TRANSCRIPT_CLOUD_OK,
    CONF_TRANSCRIPT_STT,
    DOMAIN,
)
from custom_components.comelit_vip.diagnostics import async_get_config_entry_diagnostics
from custom_components.comelit_vip.transcript import frame_energy, is_filler, is_local, percentile

LOUD, QUIET = b"\xaa" * 160, b"\xd5" * 160
# Three seconds with a few spoken words in the middle, from rhasspy/pymicro-vad (Apache-2.0), as 8 kHz A-law.
SPEECH = (Path(__file__).parent / "data" / "speech.alaw").read_bytes()
STT_DELAY = 0.1


class _Engine:
    """A speech-to-text engine that takes the stream as it comes and answers a moment after its end."""

    supported_languages = ["en", "de"]  # noqa: RUF012

    def __init__(self, texts: list[str]) -> None:
        self.texts, self.calls, self.first_chunk_at = texts, [], []

    async def async_process_audio_stream(self, metadata, stream):
        loop = asyncio.get_running_loop()
        size, started = 0, None
        async for chunk in stream:
            started = started or loop.time()
            size += len(chunk)
        self.calls.append((metadata.language, size))
        self.first_chunk_at.append(started)
        await asyncio.sleep(STT_DELAY)
        if size < 16000:  # the silence that wakes the engine, or a click
            return stt.SpeechResult(None, stt.SpeechResultState.ERROR)
        text = self.texts.pop(0) if self.texts else "und so weiter"
        return stt.SpeechResult(text, stt.SpeechResultState.SUCCESS)


@pytest.fixture
def heard(monkeypatch):
    """A speech-to-text engine behind the voice detector of the Assist pipeline, as in an installation."""
    engine = _Engine(["Guten Tag, ein Paket für Sie.", "Ich stelle es vor die Tür."])
    monkeypatch.setattr("homeassistant.components.stt.async_get_speech_to_text_engine", lambda hass, engine_id: engine)
    return engine


@pytest.fixture
def engine(heard, monkeypatch):
    """The same without that detector: the sound level decides, so LOUD is speech. For how utterances are cut."""
    monkeypatch.setattr(transcript, "_microvad", lambda: None)
    return heard


def _feed(hub, alaw: bytes) -> None:
    for start in range(0, len(alaw), 160):
        hub._on_call_audio(alaw[start : start + 160])


def _hiss(seconds: float = 4.0) -> bytes:
    """A quiet line with a loud burst of noise every second: what set the old detector off."""
    noise = random.Random(1)
    samples = [int(noise.gauss(0, 3000 if (number // 800) % 10 == 0 else 60)) for number in range(int(8000 * seconds))]
    return audioop.lin2alaw(struct.pack(f"<{len(samples)}h", *samples), 2)


def _on(hub, engine_id: str = "stt.faster_whisper"):
    live = hub.transcript
    live.enabled, live.engine_id, live.interim = True, engine_id, False
    return live


def _say(hub, frames: int) -> None:
    for _ in range(frames):
        hub._on_call_audio(LOUD)


def _pause(hub, frames: int = 30) -> None:
    for _ in range(frames):
        hub._on_call_audio(QUIET)


def _entity(hass, key: str) -> str:
    return er.async_get(hass).async_get_entity_id("sensor", DOMAIN, f"{UNIQUE_ID}_{key}")


def test_energy_and_percentiles():
    assert frame_energy(LOUD) > 30000 and frame_energy(QUIET) < 10 and frame_energy(b"") == 0
    assert percentile([], 0.5) is None and percentile([10, 20, 30, 40], 0.5) == 30 and percentile([5], 0.95) == 5


async def test_utterances_become_turns_soon_after_they_end(hass, entry, panel, engine, caplog):  # noqa: F811
    hub = entry.runtime_data
    live = _on(hub)
    events = []

    @callback
    def _keep(event) -> None:
        events.append(dict(event.data))

    hass.bus.async_listen(BUS_EVENT, _keep)
    await _ringing(hub, panel)
    sensor = _entity(hass, "live_transcript")

    logging.getLogger("custom_components.comelit_vip.satellite").setLevel(logging.DEBUG)  # as the Log level select does
    with caplog.at_level(logging.DEBUG):
        _say(hub, 40)
        _pause(hub)  # 600 ms: more than the 500 ms that end an utterance
        await until(lambda: len(live.turns) == 1)
        state = hass.states.get(sensor)
        assert state.state == "Guten Tag, ein Paket für Sie."
        assert state.attributes["active"] is True and state.attributes["call_id"] == hub.ring_id
        _say(hub, 40)
        _pause(hub)
        await until(lambda: len(live.turns) == 2)

    assert [(turn["who"], turn["text"]) for turn in live.turns] == [
        ("visitor", "Guten Tag, ein Paket für Sie."),
        ("visitor", "Ich stelle es vor die Tür."),
    ]
    assert hass.states.get(sensor).attributes["turns"][1]["text"] == "Ich stelle es vor die Tür."
    segments = [event for event in events if event["type"] == "transcript_segment"]
    assert [event["text"] for event in segments] == [turn["text"] for turn in live.turns]
    assert segments[0]["call_id"] == hub.ring_id and segments[0]["who"] == "visitor"
    # The sound went to the engine as 16 kHz PCM, in German, with a little from before the first word.
    spoken = [call for call in engine.calls if call[1] > 16000]
    assert all(language == "de" for language, _size in spoken)
    assert spoken[0][1] >= 40 * 640
    # Not a word of it in any log.
    assert "Paket" not in caplog.text and "Tür" not in caplog.text
    assert "transcribed" in caplog.text


async def test_text_is_there_within_the_engines_time_plus_little(hass, entry, panel, engine):  # noqa: F811
    hub = entry.runtime_data
    live = _on(hub)
    await _ringing(hub, panel)
    await until(lambda: len(engine.calls) == 1)  # the engine was woken when the ring came
    engine.texts[:] = [f"Satz {number}" for number in range(8)]

    for number in range(8):
        _say(hub, 30)
        _pause(hub)
        await until(lambda number=number: len(live.turns) == number + 1)

    report = (await async_get_config_entry_diagnostics(hass, entry))["history"]["live_transcript"]
    assert report["utterances"] == 8
    engine_ms = STT_DELAY * 1000
    assert engine_ms <= report["end_of_speech_to_text_ms"]["p50"] < engine_ms + 50
    assert report["end_of_speech_to_text_ms"]["p95"] < engine_ms + 50
    assert report["our_overhead_ms"]["p95"] < 50
    assert "Satz" not in str(report)


async def test_sound_reaches_the_engine_while_it_is_spoken(hass, entry, panel, engine):  # noqa: F811
    """Streaming: the engine has the first sound long before the utterance is over."""
    hub = entry.runtime_data
    live = _on(hub)
    await _ringing(hub, panel)
    await until(lambda: len(engine.calls) == 1)
    loop = asyncio.get_running_loop()

    _say(hub, 10)
    await asyncio.sleep(0.2)  # the visitor is still speaking
    assert len(engine.calls) == 1 and live.turns == []
    still_speaking = loop.time()
    _say(hub, 10)
    _pause(hub)
    await until(lambda: len(live.turns) == 1)

    assert engine.first_chunk_at[-1] < still_speaking


async def test_long_speech_shows_interim_text_and_is_cut_into_pieces(hass, entry, panel, engine):  # noqa: F811
    hub = entry.runtime_data
    live = _on(hub)
    live.interim = True
    await _ringing(hub, panel)
    await until(lambda: len(engine.calls) == 1)
    engine.texts[:] = ["Guten", "Guten Tag, ich bin", "Guten Tag, ich bin der Nachbar von oben."]

    _say(hub, 80)  # 1.6 s without a pause: one interim transcription is due
    await until(lambda: live.partial != "")
    assert live.partial == "Guten"
    assert hass.states.get(_entity(hass, "live_transcript")).attributes["partial"] == "Guten"

    _say(hub, 500 - 80)  # ten seconds in all: the utterance is cut, so the text does not wait for a pause
    await until(lambda: len(live.turns) == 1, passes=1200)

    assert live.partial == ""  # the final text replaced the interim one


async def test_what_we_say_is_added_without_listening(hass, entry, panel, engine):  # noqa: F811
    hub = entry.runtime_data
    live = _on(hub)
    await _ringing(hub, panel)

    await hub.async_speak("Ich komme gleich.")

    assert [(turn["who"], turn["text"]) for turn in live.turns] == [("wir", "Ich komme gleich.")]
    assert all(size <= 16000 for _language, size in engine.calls)  # nothing of ours went to the engine


async def test_off_means_nothing_is_transcribed(hass, entry, panel, engine):  # noqa: F811
    hub = entry.runtime_data
    await _ringing(hub, panel)

    _say(hub, 40)
    _pause(hub)
    await hub.async_speak("Moment.")
    await asyncio.sleep(0.3)

    assert engine.calls == [] and hub.transcript.turns == [] and len(hub.transcript.history) == 0
    assert hass.states.get(_entity(hass, "live_transcript")).state == "unknown"


async def test_an_engine_that_is_not_local_is_not_used_without_a_yes(hass, entry, panel, engine, caplog):  # noqa: F811
    hub = entry.runtime_data
    live = _on(hub, "stt.home_assistant_cloud")
    await _ringing(hub, panel)

    _say(hub, 40)
    _pause(hub)
    await asyncio.sleep(0.3)
    assert engine.calls == [] and "not known to run locally" in caplog.text

    live.cloud_ok = True
    _say(hub, 40)
    _pause(hub)
    await until(lambda: len(live.turns) == 1)

    assert is_local(hass, "stt.faster_whisper") and not is_local(hass, "stt.home_assistant_cloud") and not is_local(hass, None)


async def test_options_ask_before_a_cloud_engine(hass, entry):  # noqa: F811
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    wanted = {CONF_LIVE_TRANSCRIPT: True, CONF_TRANSCRIPT_STT: "stt.home_assistant_cloud", CONF_RTSP_PORT: 18998}

    result = await hass.config_entries.options.async_configure(flow["flow_id"], grouped(wanted))
    assert result["errors"] == {"base": "stt_not_local"}

    result = await hass.config_entries.options.async_configure(
        flow["flow_id"], grouped({**wanted, CONF_TRANSCRIPT_CLOUD_OK: True})
    )
    assert result["type"] == "create_entry"
    await hass.async_block_till_done()  # the new port reloads the entry


async def test_transcript_is_kept_with_the_history_and_is_there_after_a_restart(hass, entry, panel, engine):  # noqa: F811
    hub = entry.runtime_data
    live = _on(hub)
    connection = await panel.ring()
    await until(lambda: hub._ring() is not None)
    _say(hub, 40)
    _pause(hub)
    await until(lambda: len(live.turns) == 1)
    _say(hub, 40)  # still speaking when the call ends: the open utterance is taken too

    await panel.release(connection, 0)
    await until(lambda: len(live.history) == 1, passes=1200)

    assert [turn["text"] for turn in live.history[0]["turns"]] == [
        "Guten Tag, ein Paket für Sie.",
        "Ich stelle es vor die Tür.",
    ]
    assert live.history[0]["type"] == "ring" and live.call_id == ""
    assert hass.states.get(_entity(hass, "live_transcript")).attributes["active"] is False
    last = hass.states.get(_entity(hass, "last_transcript"))
    assert last.state == "Ich stelle es vor die Tür." and len(last.attributes["turns"]) == 2

    hass.config_entries.async_update_entry(entry, options={**entry.options, CONF_LIVE_TRANSCRIPT: True})
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()

    last = hass.states.get(_entity(hass, "last_transcript"))
    assert last.state == "Ich stelle es vor die Tür." and last.attributes["turns"][0]["who"] == "visitor"

    await hass.services.async_call(DOMAIN, "delete_transcripts", {}, blocking=True)
    assert hass.states.get(_entity(hass, "last_transcript")).state == "unknown"
    assert entry.runtime_data._history()["transcripts"] == []


async def test_old_transcripts_go_and_the_list_shows_previews(hass, entry):  # noqa: F811
    live = entry.runtime_data.transcript
    turn = {"t": "x", "who": "visitor", "text": "Hallo, ist jemand da?"}
    live.history.append({"call_id": "old", "type": "ring", "at": "2020-01-01T10:00:00+00:00", "turns": [turn]})
    for number in range(3):
        live.history.append({"call_id": f"c{number}", "type": "ring", "at": "2999-01-01T10:00:00+00:00", "turns": [turn]})

    live.prune()
    entry.runtime_data._notify("transcript", {})

    assert [item["call_id"] for item in live.history] == ["c0", "c1", "c2"]
    recent = hass.states.get(_entity(hass, "last_transcript")).attributes["recent"]
    assert len(recent) == 2 and recent[0]["preview"] == "Hallo, ist jemand da?"


async def test_the_satellites_pipeline_is_not_doubled(hass, entry, panel, engine):  # noqa: F811
    """While the responder converses, its pipeline hears the visitor. The text comes from there, once."""
    hub = entry.runtime_data
    live = _on(hub)
    await _ringing(hub, panel)
    await until(lambda: len(engine.calls) == 1)
    hub.conversation_active = True

    _say(hub, 40)
    _pause(hub)
    live.add("visitor", "Vom Pipeline gehört.")
    await asyncio.sleep(0.3)

    assert len(engine.calls) == 1
    assert [turn["text"] for turn in live.turns] == ["Vom Pipeline gehört."]


# ---------------------------------------------------------------------- 0.3.5: a real voice detector
def test_filler_words_alone_are_no_text():
    for text in ("Yeah.", "Yes", " okay! ", "Ja.", "Hm", "Thank you.", "Vielen Dank.", ".", "…", "", "?!"):
        assert is_filler(text), text
    assert is_filler("Untertitel der Amara.org-Community") and is_filler("Untertitelung des ZDF, 2020")
    for text in ("Ja, ich bin der Paketbote.", "Yeah, a parcel for you", "Danke, tschüss!", "Nein", "DHL"):
        assert not is_filler(text), text


async def test_noise_is_no_utterance(hass, entry, panel, heard):  # noqa: F811
    """On a 6741W the line hisses. 0.3.4 cut that into utterances, and the engine answered some with "Yeah."."""
    hub = entry.runtime_data
    live = _on(hub)
    heard.texts[:] = ["Yeah."] * 20
    await _ringing(hub, panel)
    await until(lambda: len(heard.calls) == 1)  # the engine was woken
    hiss = _hiss()
    assert max(frame_energy(hiss[start : start + 160]) for start in range(0, len(hiss), 160)) > 2000  # loud enough for 0.3.4

    _feed(hub, hiss)
    _pause(hub)
    await asyncio.sleep(0.3)

    assert len(heard.calls) == 1 and live.turns == [] and live.segments == 0
    assert live.detector == "microvad"


async def test_speech_is_heard_by_the_detector_of_the_assist_pipeline(hass, entry, panel, heard, caplog):  # noqa: F811
    hub = entry.runtime_data
    live = _on(hub)
    await _ringing(hub, panel)
    logging.getLogger("custom_components.comelit_vip.satellite").setLevel(logging.DEBUG)

    with caplog.at_level(logging.DEBUG):
        _feed(hub, _hiss(1.0) + SPEECH)
        _pause(hub)
        await until(lambda: len(live.turns) == 1)

    assert live.turns[0]["text"] == "Guten Tag, ein Paket für Sie."
    report = live.report()
    assert report["voice_detector"] == "microvad" and report["utterances"] == 1
    assert report["utterances_dropped"] == {"too little voice": 0, "a filler word alone": 0}
    line = next(record.getMessage() for record in caplog.records if "transcribed" in record.getMessage())
    assert "(microvad): kept" in line and "voice for" in line


async def test_a_filler_word_alone_is_dropped(hass, entry, panel, heard, caplog):  # noqa: F811
    hub = entry.runtime_data
    live = _on(hub)
    live.interim = True
    heard.texts[:] = ["Yeah.", "Yeah.", "Yeah."]
    await _ringing(hub, panel)
    logging.getLogger("custom_components.comelit_vip.satellite").setLevel(logging.DEBUG)

    with caplog.at_level(logging.DEBUG):
        _feed(hub, _hiss(1.0) + SPEECH)
        _pause(hub)
        await until(lambda: live.dropped["a filler word alone"] == 1)

    assert live.turns == [] and live.partial == "" and live.latest == ""
    assert "dropped, a filler word alone" in caplog.text and "Yeah" not in caplog.text


async def test_a_click_is_no_utterance_and_a_short_noise_is_dropped(hass, entry, panel, engine, caplog):  # noqa: F811
    """Without the detector the sound level decides. A click starts nothing; a short burst is sent, and its text dropped."""
    hub = entry.runtime_data
    live = _on(hub)
    engine.texts[:] = ["Yeah."]
    await _ringing(hub, panel)
    await until(lambda: len(engine.calls) == 1)
    logging.getLogger("custom_components.comelit_vip.satellite").setLevel(logging.DEBUG)

    _say(hub, 2)  # 40 ms
    _pause(hub)
    await asyncio.sleep(0.2)
    assert len(engine.calls) == 1 and live.detector == "energy"

    with caplog.at_level(logging.DEBUG):
        _say(hub, 6)  # 120 ms: an utterance starts, with too little voice in it
        _pause(hub)
        await until(lambda: live.dropped["too little voice"] == 1)

    assert live.turns == [] and "(energy): dropped, too little voice" in caplog.text


async def test_without_the_detector_the_sound_level_decides(hass, entry, panel, heard, monkeypatch, caplog):  # noqa: F811
    """The detector is Home Assistant's, not ours: if it is not there, or breaks, the transcript goes on without it."""
    from homeassistant.components.assist_pipeline import audio_enhancer

    hub = entry.runtime_data
    live = _on(hub)
    real = audio_enhancer.MicroVadSpeexEnhancer

    class _Breaks(real):
        def enhance_chunk(self, audio, timestamp_ms):
            raise AttributeError("Process10ms")  # what a renamed call in the library looks like

    monkeypatch.setattr(audio_enhancer, "MicroVadSpeexEnhancer", _Breaks)
    await _ringing(hub, panel)
    _say(hub, 40)
    _pause(hub)
    await until(lambda: len(live.turns) == 1)
    assert live.detector == "energy" and caplog.text.count("the voice detector failed (AttributeError)") == 1

    def _gone(*args):
        raise ImportError("pymicro_vad")

    monkeypatch.setattr(audio_enhancer, "MicroVadSpeexEnhancer", _gone)
    live._reset_detector()
    _say(hub, 40)
    _pause(hub)
    await until(lambda: len(live.turns) == 2)
    assert live.detector == "energy" and "no voice detector from the Assist pipeline (ImportError)" in caplog.text
