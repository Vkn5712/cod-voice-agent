"""A telephone line made of free, local parts: a voice that speaks, a phone-quality channel, and a recogniser that listens.

It stands in for Bolna's own voices and recogniser, so that the agent can be tested on what a machine heard and not on
what was typed. It is not the voice or the recogniser that a real Bolna call uses.
"""
import os
import re
import wave
from functools import cache, lru_cache
from pathlib import Path

import numpy as np

MODELS = Path(os.environ.get("VOICE_MODELS", "models"))
VOICES = {"agent": ("hi_IN-priyamvada-medium", None), "hi": ("hi_IN-rohan-medium", None), "en": ("en_GB-vctk-medium", "p251"),
          "agent_en": ("en_GB-vctk-medium", "p248")}       # p248 and p251 are Indian speakers
RATE = 8000


@cache
def _voice(name: str):
    from piper import PiperVoice
    return PiperVoice.load(MODELS / f"{name}.onnx")


def speak(text: str, who: str) -> np.ndarray:
    """Speech at 8,000 samples a second, as floats between -1 and 1."""
    from piper import SynthesisConfig
    name, speaker = VOICES[who]
    voice = _voice(name)
    config = SynthesisConfig(speaker_id=voice.config.speaker_id_map[speaker] if speaker else None)
    audio = np.concatenate([c.audio_float_array for c in voice.synthesize(text, config)] or [np.zeros(1)])
    return _resample(audio, voice.config.sample_rate)


def _resample(audio: np.ndarray, rate: int) -> np.ndarray:
    """Keeps 300 to 3,400 Hz, which is what a phone call carries, and drops to 8,000 samples a second."""
    spectrum, hz = np.fft.rfft(audio), np.fft.rfftfreq(len(audio), 1 / rate)
    spectrum[(hz < 300) | (hz > 3400)] = 0
    narrow = np.fft.irfft(spectrum, len(audio))
    at = np.arange(0, len(audio) / rate, 1 / RATE)
    return np.interp(at, np.arange(len(audio)) / rate, narrow).astype(np.float32)


def phone(audio: np.ndarray, noise_db: float, seed: int) -> np.ndarray:
    """Background noise at this many decibels below the voice, then the 8-bit mu-law coding of phone networks."""
    loud = np.sqrt(np.mean(audio ** 2)) or 1
    white = np.random.default_rng(seed).normal(size=len(audio))
    rumble = np.convolve(white, np.ones(6) / 6, "same")          # street noise has more low tones than white noise
    noisy = audio + rumble / np.sqrt(np.mean(rumble ** 2)) * loud * 10 ** (-noise_db / 20)
    noisy = np.clip(noisy / max(1e-6, np.abs(noisy).max()) * .8, -1, 1)
    coded = np.round((np.sign(noisy) * np.log1p(255 * np.abs(noisy)) / np.log(256) + 1) * 127.5) / 127.5 - 1
    return (np.sign(coded) * (256 ** np.abs(coded) - 1) / 255).astype(np.float32)


@lru_cache(1)
def _whisper():
    from faster_whisper import WhisperModel
    return WhisperModel(str(MODELS / "whisper-turbo"), device="cpu", compute_type="int8", cpu_threads=4)


def listen(audio: np.ndarray, lang: str) -> str:
    at = np.arange(0, len(audio) / RATE, 1 / 16000)
    wide = np.interp(at, np.arange(len(audio)) / RATE, audio).astype(np.float32)
    wide = np.concatenate([np.zeros(4000, np.float32), wide, np.zeros(8000, np.float32)])
    segments, _ = _whisper().transcribe(wide, language=lang, beam_size=3, condition_on_previous_text=False,
                                        hotwords="ऑर्डर डिलीवरी कैंसल कन्फ़र्म परसों साढ़े" if lang == "hi" else None)
    return re.sub(r"\s+", " ", "".join(s.text for s in segments)).strip()


def save(path: Path, audio: np.ndarray):
    with wave.open(str(path), "wb") as f:
        f.setnchannels(1), f.setsampwidth(2), f.setframerate(RATE)
        f.writeframes((np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes())
