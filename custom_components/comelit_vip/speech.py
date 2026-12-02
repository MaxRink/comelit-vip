"""Turning text-to-speech sound into what the entrance's speaker takes, while it is still arriving."""

from __future__ import annotations

import struct

try:
    # Not in Python itself since 3.13; Home Assistant brings it.
    import audioop
except ImportError:  # pragma: no cover - then every sound goes through ffmpeg
    audioop = None
try:
    # A requirement of Home Assistant's voice pipeline, which this integration depends on.
    from pyspeex_noise import AudioProcessor
except ImportError:  # pragma: no cover - then the sound goes on as it came
    AudioProcessor = None

LIMIT = 0.89 * 32767  # the same ceiling as the limiter of the ffmpeg path
BLOCK = 320  # 20 ms of 8 kHz, 16 bit
HEADER_MAX = 4096
ENHANCE_CHUNK = 320  # 10 ms of 16 kHz, 16 bit: what the noise suppression takes at a time


class Upsampler:
    """Brings the entrance's sound, A-law at 8 kHz, to 16 bit PCM at 16 kHz for speech-to-text.

    Unfiltered, ``repeat`` writes every sample twice, as 0.3.6 does. Filtered,
    the samples in between are interpolated, with the state kept from frame
    to frame: no step at a frame's edge, and less of a mirror image above 4 kHz.
    """

    def __init__(self, repeat) -> None:
        self._repeat = repeat
        self._state = None
        self._enhance: tuple = (0, 0, None, b"")  # noise level, gain, the processor, what waits for a full 10 ms

    def __call__(self, alaw: bytes, *, filtered: bool, noise: int = 0, gain: int = 0) -> bytes:
        """Return the PCM of one piece of sound.

        ``noise`` (0 to 4) and ``gain`` (0 to 31) are noise suppression and
        automatic gain, on the scale and with the library of Home Assistant's
        own voice pipeline. 0 and 0: the sound is not touched.
        """
        if not filtered or audioop is None:
            self._state = None
            pcm = self._repeat(alaw)
        else:
            pcm, self._state = audioop.ratecv(audioop.alaw2lin(alaw, 2), 2, 1, 8000, 16000, self._state)
        if not (noise or gain) or AudioProcessor is None:
            return pcm
        if self._enhance[:2] != (noise, gain):
            # The scaling of homeassistant.components.assist_pipeline.audio_enhancer.
            self._enhance = (noise, gain, AudioProcessor(gain * 300, noise * -15), b"")
        processor, pcm = self._enhance[2], self._enhance[3] + pcm
        whole = len(pcm) - len(pcm) % ENHANCE_CHUNK
        self._enhance = (noise, gain, processor, pcm[whole:])
        return b"".join(processor.Process10ms(pcm[at : at + ENHANCE_CHUNK]).audio for at in range(0, whole, ENHANCE_CHUNK))


class WavToAlaw:
    """Takes a PCM WAV in pieces and gives G.711 A-law, 8 kHz, mono, piece by piece.

    The gain is applied with a limiter: a block that would go over the
    ceiling is turned down as a whole, at once, and the level comes back
    slowly. So loud is not cut off flat. ``feed`` raises ValueError when the
    sound is not 16 bit PCM WAV; ``buffer`` then holds all that was fed.
    """

    def __init__(self, gain: float = 1.0) -> None:
        if audioop is None:
            raise ValueError("no audioop")
        self.buffer = bytearray()
        self.gain = max(gain, 0.0)
        self.rate = 0
        self.channels = 0
        self._factor = self.gain
        self._state = None
        self.started = False

    def _header(self) -> bool:
        """Read the header once enough of it is there. Returns whether the sound data has begun."""
        data = self.buffer
        if len(data) < 12:
            return False
        if data[:4] != b"RIFF" or data[8:12] != b"WAVE":
            raise ValueError("not a WAV")
        offset = 12
        while offset + 8 <= len(data):
            name, size = bytes(data[offset : offset + 4]), struct.unpack_from("<I", data, offset + 4)[0]
            if name == b"fmt ":
                if offset + 24 > len(data):
                    return False
                tag, self.channels, self.rate, _bytes, _align, bits = struct.unpack_from("<HHIIHH", data, offset + 8)
                if tag != 1 or bits != 16 or self.channels not in (1, 2) or not self.rate:
                    raise ValueError("not 16 bit PCM")
            elif name == b"data":
                if not self.rate:
                    raise ValueError("no format before the data")
                del data[: offset + 8]
                return True
            offset += 8 + size + (size & 1)
        if len(data) > HEADER_MAX:
            raise ValueError("no data in the WAV")
        return False

    def feed(self, data: bytes) -> bytes:
        """Take the next piece; return the A-law that is ready."""
        self.buffer += data
        if not self.started:
            if not self._header():
                return b""
            self.started = True
        frame = 2 * self.channels
        usable = len(self.buffer) - len(self.buffer) % frame
        pcm = bytes(self.buffer[:usable])
        del self.buffer[:usable]
        if not pcm:
            return b""
        if self.channels == 2:
            pcm = audioop.tomono(pcm, 2, 0.5, 0.5)
        if self.rate != 8000:
            pcm, self._state = audioop.ratecv(pcm, 2, 1, self.rate, 8000, self._state)
        return audioop.lin2alaw(self._level(pcm), 2)

    def _level(self, pcm: bytes) -> bytes:
        blocks = []
        for start in range(0, len(pcm), BLOCK):
            block = pcm[start : start + BLOCK]
            wanted = min(self.gain, LIMIT / (audioop.max(block, 2) or 1))
            self._factor = wanted if wanted < self._factor else min(wanted, self._factor * 1.1)
            blocks.append(audioop.mul(block, 2, self._factor))
        return b"".join(blocks)
