"""A live transcript of what the visitor says, through Home Assistant's speech-to-text. Opt-in.

Whenever a call has its sound open, the entrance's sound is cut into
utterances by a voice detector and each utterance is streamed to the
speech-to-text engine while it is still being spoken. The detector is the one
of Home Assistant's Assist pipeline (microVAD), which tells a voice from the
hiss and the traffic of an entrance; without it, the sound level decides, as
it did up to 0.3.4. A speech-to-text engine makes words out of noise ("Yeah.",
"Thank you."), so an utterance with too little voice in it is dropped, and so
is a text that is one of those words alone. The text is there as
soon as the engine answers after the end of the utterance. What we say
ourselves is known text and is added without any recognition.

Home Assistant's speech-to-text interface returns one result per stream and
has no partial results. So, for an utterance that goes on, the sound so far is
transcribed again every second and a half and shown as ``partial`` until the
final text replaces it.

Nothing here is ever logged but lengths and times.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections import deque
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

from homeassistant.components import stt
from homeassistant.helpers import entity_registry as er

from .assist_satellite import _PCM, alaw_to_pcm16k
from .const import EVENT_TRANSCRIPT_SEGMENT
from .speech import Upsampler

if TYPE_CHECKING:
    from .hub import ComelitVipHub

_LOGGER = logging.getLogger(f"{__package__}.satellite")

FRAME_MS = 20
PRE_ROLL_FRAMES = 25  # 500 ms kept from before speech was noticed: the detector answers late
MAX_SEGMENT_MS = 10_000  # an utterance is cut here, so long speech still shows
INTERIM_EVERY = 1.5  # seconds between the interim transcriptions of an utterance that goes on
MIN_SPEECH_MS = 200  # shorter than this is a click, not a word
PARTIAL_MIN_GAP = 0.25  # at most four updates a second for interim text
HISTORY_CALLS = 50
# The voice detector says how likely a frame is speech. An utterance starts after ONSET_MS of frames at
# VOICE_START or above, and goes on while frames reach VOICE_CONTINUE. White noise stays below 0.1.
VOICE_START = 0.5
VOICE_CONTINUE = 0.3
ONSET_MS = 100
MIN_VOICED_MS = 200  # an utterance with less voice than this in it is noise, whatever the engine made of it
VAD_CHUNK = 320  # 10 ms of 16 kHz PCM, what the detector takes
# Without the detector: the mean absolute sample value above which a frame counts as speech, and how far
# above the noise it must be.
ENERGY_FLOOR = 250
ENERGY_OVER_NOISE = 3.0
# What speech-to-text engines make of noise and of silence. A text that is one of these alone is dropped.
FILLERS = frozenset(
    {
        *[
            "yeah",
            "yes",
            "yep",
            "yup",
            "ok",
            "okay",
            "oh",
            "ah",
            "uh",
            "um",
            "hm",
            "hmm",
            "mhm",
            "mm",
            "ja",
            "jo",
            "aha",
            "so",
            "you",
            "bye",
            "danke",
            "thanks",
            "tschüss",
        ],
        "thank you",
        "thank you very much",
        "thanks for watching",
        "thank you for watching",
        "vielen dank",
        "danke schön",
        "bis zum nächsten mal",
    }
)
FILLER_STARTS = ("untertitel", "copyright")  # "Untertitel der Amara.org-Community" and its kind
# Engines that run on the local network. Any other needs the owner's explicit yes.
LOCAL_PLATFORMS = frozenset({"wyoming", "whisper", "faster_whisper", "vosk", "speech_to_phrase", "sherpa_onnx", "stt_local"})

_MAGNITUDE = [abs(int.from_bytes(entry[:2], "little", signed=True)) for entry in _PCM]


def frame_energy(alaw: bytes) -> float:
    """Return the mean absolute sample value of an A-law frame."""
    return sum(_MAGNITUDE[byte] for byte in alaw) / len(alaw) if alaw else 0.0


def is_filler(text: str) -> bool:
    """Return whether a text is nothing a visitor said: no word at all, or one of the words engines make of noise."""
    plain = " ".join("".join(char if char.isalnum() else " " for char in text.casefold()).split())
    return not plain or plain in FILLERS or plain.startswith(FILLER_STARTS)


def _microvad() -> Any | None:
    """Return the voice detector of Home Assistant's Assist pipeline, or None if it cannot be had."""
    try:
        from homeassistant.components.assist_pipeline.audio_enhancer import MicroVadSpeexEnhancer

        return MicroVadSpeexEnhancer(0, 0, True)  # no gain, no noise suppression: only the detector
    except Exception as err:
        _LOGGER.warning("no voice detector from the Assist pipeline (%s); the sound level decides instead", type(err).__name__)
        return None


def percentile(values: list[float], share: float) -> int | None:
    """Return the value below which ``share`` of the values lie, or None without values."""
    if not values:
        return None
    ordered = sorted(values)
    return round(ordered[min(int(len(ordered) * share), len(ordered) - 1)])


class LiveTranscript:
    """Cuts the entrance's sound into utterances and has them transcribed as they come."""

    def __init__(self, hub: ComelitVipHub) -> None:
        self.hub = hub
        self._upsample = Upsampler(alaw_to_pcm16k)
        self.enabled = False
        self.engine_id: str | None = None  # an stt entity; None takes the satellite's pipeline
        self.cloud_ok = False
        self.interim = True
        self.vad_ms = 500
        self.use_vad = True  # off: the sound level decides, as up to 0.3.4
        self.keep_days = 30
        # The call being transcribed.
        self.call_id = ""
        self.call_type = ""
        self.started: datetime | None = None
        self.turns: list[dict] = []
        self.partial = ""
        self.latest = ""
        # Calls that are over, newest last.
        self.history: deque[dict] = deque(maxlen=HISTORY_CALLS)
        self.decisions: deque[dict] = deque(maxlen=50)
        self.vad_seconds: deque[dict] = deque(maxlen=180)
        # The voice detector: "microvad", or "energy" if that one is not to be had. Chosen at the first sound of a call.
        self.detector = ""
        self._vad: Any | None = None
        self._vad_rest = b""
        self._noise = 100.0
        self._onset_ms = 0
        self._voiced: dict | None = None  # of the utterance that is open: ms of voice, and the detector's highest answer
        self._heard = {"ms": 0, "voice_ms": 0, "peak": 0.0}  # of the whole call, for one line at its end
        self._second = {"ms": 0, "voice_ms": 0, "peak": 0.0, "level": 0.0}  # of the second that is running
        self._pre: deque[bytes] = deque(maxlen=PRE_ROLL_FRAMES)
        self._speech_ms = 0
        self._silence_ms = 0
        self._queue: asyncio.Queue[bytes | None] | None = None
        self._buffer = bytearray()
        self._last_interim = 0.0
        self._last_partial = 0.0
        self._pending: set[asyncio.Task] = set()
        self._warned = False
        # Times, never words.
        self.segments = 0
        self.dropped = {"too little voice": 0, "a filler word alone": 0}
        self.final_ms: list[float] = []  # end of speech to the final text
        self.overhead_ms: list[float] = []  # of that, what was not the engine
        self.interim_ms: list[float] = []  # sound in to interim text

    # ------------------------------------------------------------------ the engine
    def _engine(self) -> tuple[Any, str] | None:
        """Return the speech-to-text engine and the language to ask it for, or None if there is none to use."""
        hass = self.hub.hass
        engine_id, language = self.engine_id, None
        if not engine_id:
            with contextlib.suppress(Exception):
                from homeassistant.components.assist_pipeline import async_get_pipeline

                satellite = self.hub.satellite
                pipeline = async_get_pipeline(hass, satellite._resolve_pipeline() if satellite else None)
                engine_id, language = pipeline.stt_engine, pipeline.stt_language
        engine = stt.async_get_speech_to_text_engine(hass, engine_id) if engine_id else None
        if engine is None:
            return None
        if not self.cloud_ok and not is_local(hass, engine_id):
            if not self._warned:
                self._warned = True
                _LOGGER.warning(
                    "no live transcript: %s is not known to run locally. Pick a local engine, or allow this one in the options",
                    engine_id,
                )
            return None
        languages = list(getattr(engine, "supported_languages", []) or [])
        if language not in languages:
            language = next((item for item in languages if item.lower().startswith("de")), languages[0] if languages else "de")
        return engine, language

    @staticmethod
    def _metadata(language: str) -> stt.SpeechMetadata:
        return stt.SpeechMetadata(
            language=language,
            format=stt.AudioFormats.WAV,
            codec=stt.AudioCodecs.PCM,
            bit_rate=stt.AudioBitRates.BITRATE_16,
            sample_rate=stt.AudioSampleRates.SAMPLERATE_16000,
            channel=stt.AudioChannels.CHANNEL_MONO,
        )

    async def _recognise(self, engine: Any, language: str, stream: AsyncIterator[bytes]) -> str:
        try:
            result = await engine.async_process_audio_stream(self._metadata(language), stream)
        except Exception as err:
            _LOGGER.info("speech-to-text failed: %s", type(err).__name__)
            return ""
        return (result.text or "").strip() if result.result == stt.SpeechResultState.SUCCESS else ""

    # ------------------------------------------------------------------ a call
    def begin(self, call_id: str, call_type: str, *, keep_detector: bool = False) -> None:
        """Start the transcript of a call, and wake the engine so that the first utterance does not wait for it."""
        self.call_id, self.call_type, self.started = call_id, call_type, datetime.now(UTC)
        self.turns, self.partial, self.latest = [], "", ""
        if not keep_detector:
            self._reset_detector()
        self.hub._notify("transcript", {})
        if self.enabled and (found := self._engine()) is not None:

            async def _silence() -> AsyncIterator[bytes]:
                yield bytes(16000 * 2 // 5)  # 200 ms: enough to load the model and open the connection

            self._task(self._recognise(found[0], found[1], _silence()))

    def _task(self, coro: Any) -> asyncio.Task:
        task = self.hub._spawn(coro, "comelit_vip.transcript")
        self._pending.add(task)
        task.add_done_callback(self._pending.discard)
        return task

    def add(self, who: str, text: str | None) -> None:
        """Add a turn: what the visitor said, or what we said, which is known without listening."""
        if not text or not (self.enabled or who == "visitor"):
            return
        if not self.call_id:
            self.begin(self.hub.ring_id or f"call-{datetime.now(UTC):%H%M%S}", "call")
        turn = {"t": datetime.now(UTC).isoformat(timespec="seconds"), "who": who, "text": text}
        self.turns.append(turn)
        self.latest = text
        if who == "visitor":
            self.partial = ""
        _LOGGER.debug("transcript turn by %s, %d characters", who, len(text))
        self.hub._fire({"type": EVENT_TRANSCRIPT_SEGMENT, "call_id": self.call_id, **turn})
        self.hub._notify("transcript", {})

    async def finish(self) -> None:
        """End the call's transcript: take the utterance that is still open, then keep the turns."""
        if not self.call_id:
            return
        self._end_segment()
        # Kept before the wait: a ring that comes meanwhile starts a transcript of its own.
        call_id, call_type, started, turns = self.call_id, self.call_type, self.started, self.turns
        if self._pending:
            with contextlib.suppress(Exception):
                await asyncio.wait(list(self._pending), timeout=5)
        if self._heard["ms"]:
            self.hub.capture.note("vad", call_id=call_id, sound_ms=self._heard["ms"], seconds=self.seconds_of(call_id))
            # Tells a detector that hears nothing from an entrance where nobody spoke.
            _LOGGER.debug(
                "sound of the call: %.1f s, voice for %d ms, at most %.2f (%s), %d turn(s)",
                self._heard["ms"] / 1000,
                self._heard["voice_ms"],
                self._heard["peak"],
                self.detector,
                len(turns),
            )
        if turns and self.enabled:
            record = {
                "call_id": call_id,
                "type": call_type,
                "at": (started or datetime.now(UTC)).isoformat(timespec="seconds"),
                "turns": list(turns),
            }
            self.history.append(record)
            self.prune()
            self.hub._save_history()
            # Not awaited: a slow network share must not hold up the next call's transcript.
            self.hub._spawn(self.hub.async_keep_call_transcript(dict(record)), "comelit_vip.call_transcript")
        if self.call_id == call_id:
            self.call_id, self.partial = "", ""
        self.hub._notify("transcript", {})

    def prune(self) -> None:
        """Drop transcripts older than the days the owner wants them kept."""
        oldest = (datetime.now(UTC) - timedelta(days=self.keep_days)).isoformat()
        kept = [item for item in self.history if (item.get("at") or "9") >= oldest]
        self.history.clear()
        self.history.extend(kept)

    # ------------------------------------------------------------------ the sound
    def _reset_detector(self) -> None:
        """Forget the sound of the call before. The next call gets a detector of its own: it keeps a state."""
        self._pre.clear()
        self._speech_ms = self._silence_ms = self._onset_ms = 0
        self._queue = None
        self._voiced = None
        self._buffer = bytearray()
        self.detector, self._vad, self._vad_rest = "", None, b""
        self._heard = {"ms": 0, "voice_ms": 0, "peak": 0.0}
        self._second = {"ms": 0, "voice_ms": 0, "peak": 0.0, "level": 0.0}

    def _watch(self, alaw: bytes, likely: float) -> None:
        """Keep, for each second of sound, how much voice the detector found in it and how loud it was. No sound."""
        second = self._second
        second["ms"] += FRAME_MS
        second["voice_ms"] += FRAME_MS if likely >= VOICE_START else 0
        second["peak"] = max(second["peak"], likely)
        second["level"] = max(second["level"], frame_energy(alaw))
        if second["ms"] >= 1000:
            self.vad_seconds.append(
                {
                    "call_id": self.call_id,
                    "second": self._heard["ms"] // 1000,
                    "voice_ms": second["voice_ms"],
                    "peak": round(second["peak"], 2),
                    "level": round(second["level"]),
                    "in_utterance": self._queue is not None,
                    "detector": self.detector,
                }
            )
            self._second = {"ms": 0, "voice_ms": 0, "peak": 0.0, "level": 0.0}

    def _voice(self, alaw: bytes, pcm: bytes) -> float:
        """Return how likely this frame is speech, from 0 to 1."""
        if not self.detector:
            self._vad = _microvad() if self.use_vad else None
            self.detector = "microvad" if self._vad is not None else "energy"
            _LOGGER.debug("voice detector of this call: %s", self.detector)
        if self._vad is not None:
            try:
                likely = 0.0
                self._vad_rest += pcm
                while len(self._vad_rest) >= VAD_CHUNK:
                    chunk, self._vad_rest = self._vad_rest[:VAD_CHUNK], self._vad_rest[VAD_CHUNK:]
                    # None or below zero: the detector has not heard enough yet, in the first second.
                    likely = max(likely, self._vad.enhance_chunk(chunk, 0).speech_probability or 0.0)
            except Exception as err:
                _LOGGER.warning("the voice detector failed (%s); the sound level decides instead", type(err).__name__)
                self._vad, self.detector = None, "energy"
            else:
                return likely
        energy = frame_energy(alaw)
        speech = energy > max(ENERGY_FLOOR, self._noise * ENERGY_OVER_NOISE)
        if not speech:
            self._noise += (energy - self._noise) * 0.05  # follow the background slowly
        return 1.0 if speech else 0.0

    def feed(self, alaw: bytes) -> None:
        """Take 20 ms of the entrance's sound. Cheap, on the event loop; only the engine's work is elsewhere."""
        if not self.enabled or self.hub.conversation_active:
            return  # off; or the satellite's pipeline is listening and hands us the text
        pcm = self._upsample(alaw, **self.hub.stt_sound)
        likely = self._voice(alaw, pcm)
        self._heard["ms"] += FRAME_MS
        self._heard["voice_ms"] += FRAME_MS if likely >= VOICE_START else 0
        self._heard["peak"] = max(self._heard["peak"], likely)
        self._watch(alaw, likely)
        if self._queue is None or self._voiced is None:
            # Not in an utterance. One starts after a little voice in a row, so a click starts none.
            self._pre.append(pcm)
            self._onset_ms = self._onset_ms + FRAME_MS if likely >= VOICE_START else 0
            if self._onset_ms >= ONSET_MS:
                self._start_segment(likely)
            return
        self._queue.put_nowait(pcm)
        self._buffer += pcm
        self._speech_ms += FRAME_MS
        self._voiced["ms"] += FRAME_MS if likely >= VOICE_START else 0
        self._voiced["peak"] = max(self._voiced["peak"], likely)
        self._silence_ms = 0 if likely >= VOICE_CONTINUE else self._silence_ms + FRAME_MS
        if self._silence_ms >= self.vad_ms or self._speech_ms >= MAX_SEGMENT_MS:
            self._end_segment()
        elif (
            self.interim
            and self._voiced["ms"] >= MIN_VOICED_MS
            and self._speech_ms / 1000 - self._last_interim >= INTERIM_EVERY
        ):
            self._last_interim = self._speech_ms / 1000
            self._task(self._interim(bytes(self._buffer), asyncio.get_running_loop().time()))

    def _start_segment(self, likely: float) -> None:
        onset, self._onset_ms = self._onset_ms, 0
        if not self.call_id:
            self.begin(self.hub.ring_id or f"call-{datetime.now(UTC):%H%M%S}", "call", keep_detector=True)
        found = self._engine()
        if found is None:
            self._pre.clear()
            return
        self._queue = asyncio.Queue()
        self._buffer = bytearray()
        for pcm in self._pre:
            self._queue.put_nowait(pcm)
            self._buffer += pcm
        self._pre.clear()
        self._speech_ms, self._silence_ms, self._last_interim = len(self._buffer) // 32 // FRAME_MS * FRAME_MS, 0, 0.0
        self._voiced = {"ms": onset, "peak": likely, "detector": self.detector}
        self._task(self._segment(found[0], found[1], self._queue, self._voiced))

    def _end_segment(self) -> None:
        if self._queue is not None:
            self._queue.put_nowait(None)
            self._queue = None
            self._voiced = None
            self._speech_ms = self._silence_ms = 0

    async def _segment(self, engine: Any, language: str, queue: asyncio.Queue[bytes | None], voiced: dict) -> None:
        """Stream one utterance to the engine while it is spoken, and add its text when the engine answers.

        The text is dropped if the utterance had too little voice in it, or
        if it is a filler word alone: both are what an engine makes of noise.
        """
        loop = asyncio.get_running_loop()
        times = {"bytes": 0}

        async def _stream() -> AsyncIterator[bytes]:
            while (chunk := await queue.get()) is not None:
                times["bytes"] += len(chunk)
                yield chunk
            times["end"] = loop.time()

        engine_started = loop.time()
        text = await self._recognise(engine, language, _stream())
        done = loop.time()
        if times["bytes"] < MIN_SPEECH_MS * 32:
            return
        self.segments += 1
        if "end" in times:
            self.final_ms.append((done - times["end"]) * 1000)
            del self.final_ms[:-200]
        verdict = "kept" if text else "no text"
        if voiced["ms"] < MIN_VOICED_MS:
            verdict = "too little voice"
        elif text and is_filler(text):
            verdict = "a filler word alone"
        if verdict in self.dropped:
            self.dropped[verdict] += 1
            verdict = f"dropped, {verdict}"
        elif text:
            before = loop.time()
            self.add("visitor", text)
            self.overhead_ms.append((loop.time() - before) * 1000)
            del self.overhead_ms[:-200]
        self.decisions.append(
            {
                "at": datetime.now(UTC).isoformat(timespec="seconds"),
                "call_id": self.call_id,
                "utterance_ms": times["bytes"] // 32,
                "voice_ms": voiced["ms"],
                "peak": round(voiced["peak"], 2),
                "detector": voiced["detector"],
                "characters": len(text),
                "decided": verdict,
            }
        )
        self.hub.capture.note("vad", **self.decisions[-1])
        _LOGGER.debug(
            "utterance of %d ms transcribed %d ms after its end, %d characters, engine busy %d ms; "
            "voice for %d ms, at most %.2f (%s): %s",
            times["bytes"] // 32,
            (done - times.get("end", done)) * 1000,
            len(text),
            (done - engine_started) * 1000,
            voiced["ms"],
            voiced["peak"],
            voiced["detector"],
            verdict,
        )

    async def _interim(self, pcm: bytes, taken: float) -> None:
        """Transcribe an utterance that is still going on, for the text shown meanwhile."""
        found = self._engine()
        if found is None:
            return

        async def _stream() -> AsyncIterator[bytes]:
            yield pcm

        text = await self._recognise(found[0], found[1], _stream())
        now = asyncio.get_running_loop().time()
        if not text or is_filler(text) or self._queue is None or now - self._last_partial < PARTIAL_MIN_GAP:
            return  # nothing heard, the utterance is over meanwhile, or too soon after the last update
        self._last_partial = now
        self.interim_ms.append((now - taken) * 1000)
        del self.interim_ms[:-200]
        self.partial = text
        self.hub._notify("transcript", {})

    # ------------------------------------------------------------------ reports
    def seconds_of(self, call_id: str) -> list[dict]:
        """Return what the detector made of each second of one call."""
        return [
            {k: v for k, v in second.items() if k != "call_id"} for second in self.vad_seconds if second["call_id"] == call_id
        ]

    def report(self) -> dict:
        """Return counts and times for the diagnostics. No text."""
        return {
            "enabled": self.enabled,
            "engine": self.engine_id or "the satellite's pipeline",
            "end_of_speech_ms": self.vad_ms,
            "interim": self.interim,
            "voice_detector": self.detector or "not chosen yet",
            "utterances": self.segments,
            "utterances_dropped": dict(self.dropped),
            # What the detector decided, utterance by utterance and second by second. Figures only, no words.
            "decisions": list(self.decisions),
            "seconds": list(self.vad_seconds),
            "turns_now": len(self.turns),
            "calls_kept": len(self.history),
            "end_of_speech_to_text_ms": {"p50": percentile(self.final_ms, 0.5), "p95": percentile(self.final_ms, 0.95)},
            "sound_to_interim_text_ms": {"p50": percentile(self.interim_ms, 0.5), "p95": percentile(self.interim_ms, 0.95)},
            "our_overhead_ms": {"p50": percentile(self.overhead_ms, 0.5), "p95": percentile(self.overhead_ms, 0.95)},
        }


def is_local(hass: Any, engine_id: str | None) -> bool:
    """Return whether a speech-to-text engine is known to run on the local network."""
    if not engine_id:
        return False
    entry = er.async_get(hass).async_get(engine_id)
    platform = entry.platform if entry is not None else engine_id.split(".")[-1]
    return platform in LOCAL_PLATFORMS
