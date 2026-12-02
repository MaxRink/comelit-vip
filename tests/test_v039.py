"""0.3.9: noise suppression and gain before speech-to-text, no actuator in a Building mode the options name."""

from __future__ import annotations

import math
import struct

import audioop
import pytest
from test_live_view import on, panel  # noqa: F401

from custom_components.comelit_vip import speech
from custom_components.comelit_vip.assist_satellite import alaw_to_pcm16k
from custom_components.comelit_vip.const import MODE_AUTO, MODE_BUILDING, MODE_KIT
from custom_components.comelit_vip.experiment import PRESETS, parse_variant
from custom_components.comelit_vip.speech import Upsampler
from custom_components.comelit_vip.viper.call import EXPERIMENT_DEFAULTS
from custom_components.comelit_vip.viper.models import Actuator, Door
from custom_components.comelit_vip.viper.session import ViperError

FRAME = b"\x2a\xd5" * 80  # 20 ms


def _level(pcm: bytes) -> float:
    samples = struct.unpack(f"<{len(pcm) // 2}h", pcm)
    return math.sqrt(sum(sample * sample for sample in samples) / len(samples))


def test_the_switches_are_checked_and_no_default_moved():
    assert parse_variant("stt_noise=2,stt_gain=15,building_no_actuators=on", option=True) == {
        "stt_noise": 2,
        "stt_gain": 15,
        "building_no_actuators": True,
    }
    for bad in ("stt_noise=5", "stt_gain=32", "stt_noise=-1", "building_no_actuators=maybe"):
        with pytest.raises(ValueError):
            parse_variant(bad, option=True)
    with pytest.raises(ValueError, match="the options set them"):
        parse_variant("stt_noise=2")  # not a switch of one call
    # Measured on the 6741W on 2026-12-02: video_first costs the sound a second and the picture its rate.
    assert EXPERIMENT_DEFAULTS["order"] == "together"
    assert PRESETS["baseline"] == {} and parse_variant("", option=True) == {}


def test_without_a_switch_the_sound_for_speech_to_text_is_untouched():
    up = Upsampler(alaw_to_pcm16k)
    assert up(FRAME, filtered=False) == up(FRAME, filtered=False, noise=0, gain=0) == alaw_to_pcm16k(FRAME)
    assert up._enhance[2] is None  # no processor was made


def test_gain_lifts_a_quiet_voice_and_noise_suppression_takes_a_steady_hum():
    samples = [int(600 * math.sin(2 * math.pi * 440 * at / 8000)) for at in range(160)]
    tone = audioop.lin2alaw(struct.pack("<160h", *samples), 2)

    def level(**switches) -> float:
        up = Upsampler(alaw_to_pcm16k)
        out = b"".join(up(tone, filtered=False, **switches) for _ in range(150))
        assert len(out) == 150 * 640  # 20 ms in, 20 ms out: nothing waits
        return _level(out[-6400:])

    plain = level()
    assert level(gain=31) > 2 * plain
    assert level(noise=2) < plain / 2  # a tone that never changes is a hum to it

    up = Upsampler(alaw_to_pcm16k)
    up(tone, filtered=False, noise=2, gain=31)
    first = up._enhance[2]
    up(tone, filtered=False, noise=2, gain=31)
    assert up._enhance[2] is first  # one processor, its state kept from frame to frame
    up(tone, filtered=False, noise=1, gain=0)
    assert up._enhance[2] is not first  # other settings, a new one


def test_a_piece_that_is_no_whole_10_ms_waits_for_the_rest():
    up = Upsampler(alaw_to_pcm16k)
    assert len(up(FRAME[:100], filtered=False, noise=1)) == 320  # 12.5 ms in: 10 out, 2.5 wait
    assert len(up(FRAME[:60], filtered=False, noise=1)) == 320  # 7.5 more: the next 10
    assert up._enhance[3] == b""


def test_without_the_library_the_sound_goes_on_as_it_came(monkeypatch):
    monkeypatch.setattr(speech, "AudioProcessor", None)
    assert Upsampler(alaw_to_pcm16k)(FRAME, filtered=False, noise=4, gain=31) == alaw_to_pcm16k(FRAME)


async def test_the_options_line_reaches_the_satellite_and_the_transcript(hass, on, panel):  # noqa: F811
    hub = on.runtime_data
    assert hub.stt_sound == {"filtered": False, "noise": 0, "gain": 0}
    hub.experiment = parse_variant("stt_resample=filtered,stt_noise=3,stt_gain=10", option=True)
    assert hub.stt_sound == {"filtered": True, "noise": 3, "gain": 10}
    hub.satellite._on_audio(FRAME)
    assert len(hub.satellite._audio.get_nowait()) in (320, 640)  # the filter holds one sample back at the start
    assert hub.satellite._upsample._enhance[:2] == (3, 10)
    hub.transcript.enabled = True
    hub.transcript.begin("t", "live_view")
    hub.transcript.feed(FRAME)
    assert hub.transcript._upsample._enhance[:2] == (3, 10)


async def test_an_actuator_is_refused_only_in_a_named_building_mode_with_the_switch(hass, on, panel, monkeypatch):  # noqa: F811
    hub = on.runtime_data
    sent = []

    async def _fire(*args):
        sent.append(args)

    monkeypatch.setattr(hub.session, "open_actuator", _fire)
    monkeypatch.setattr(hub.session, "open_door", _fire)
    gate = Actuator(0, "Gate", "00000102", 255, 1)

    hub.mode_option = MODE_BUILDING
    await hub.async_open(gate)  # no switch: sent, as before
    hub.experiment = parse_variant("building_no_actuators=on", option=True)
    hub.mode_option = MODE_KIT
    await hub.async_open(gate)  # Kit mode: sent
    hub.mode_option = MODE_AUTO
    hub.pm_always_on = False
    assert hub.mode == MODE_BUILDING
    await hub.async_open(gate)  # Building mode that is only inferred: sent, the panel decides
    assert len(sent) == 3

    hub.mode_option = MODE_BUILDING
    with pytest.raises(ViperError, match="Building mode"):
        await hub.async_open(gate)
    assert len(sent) == 3 and hub.press_log[-1]["result"] == "ok"  # nothing sent, and no press was noted
    await hub.async_open(Door(0, "Door", "00000100", 1))  # a door is not an actuator
    assert len(sent) == 4
