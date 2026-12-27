"""Builds the web page's data from saved test calls: python -m codagent.page <recordings> <spoken.json> <typed.json>

The caller's sound is the recording that the recogniser heard. The agent's side is spoken afterwards by a free voice.
"""
import json
import re
import sys
import wave
from pathlib import Path

import av
import numpy as np

from . import voice
from .callers import CALLERS
from .sim import ROOT

WEB = ROOT / "web"
GAP = np.zeros(int(voice.RATE * .45), np.float32)


def load(path: Path) -> np.ndarray:
    with wave.open(str(path)) as f:
        return np.frombuffer(f.readframes(f.getnframes()), "<i2").astype(np.float32) / 32767


def mp3(path: Path, audio: np.ndarray):
    with av.open(str(path), "w", format="mp3") as out:
        stream = out.add_stream("libmp3lame", rate=16000, layout="mono", bit_rate=32000)
        at = np.arange(0, len(audio) / voice.RATE, 1 / 16000)
        wide = (np.clip(np.interp(at, np.arange(len(audio)) / voice.RATE, audio), -1, 1) * 32767).astype("<i2")
        for i in range(0, len(wide), 1152):
            frame = av.AudioFrame.from_ndarray(wide[None, i:i + 1152].copy(), format="s16", layout="mono")
            frame.sample_rate, frame.pts = 16000, i
            out.mux(stream.encode(frame.reformat(format="s16p") if stream.format.name == "s16p" else frame))
        out.mux(stream.encode(None))


def level(audio: np.ndarray) -> np.ndarray:
    return audio / max(1e-6, np.abs(audio).max()) * .7


def sound(call: dict, recordings: Path) -> tuple[np.ndarray, list]:
    """The whole call as sound, and when each turn starts."""
    parts, starts, now = [], [], 0
    for i, t in enumerate(call["turns"]):
        starts.append(round(now / voice.RATE, 2))
        if "say" not in t:
            continue
        if t["who"] == "caller":
            piece = load(recordings / f"{call['id']}-{i}.wav")
        else:
            piece = voice.speak(t["say"], "agent" if re.search("[ऀ-ॿ]", t["say"]) else "agent_en")
        parts += [level(piece), GAP]
        now += len(piece) + len(GAP)
    return np.concatenate(parts), starts


def score(calls: list[dict]) -> dict:
    return {"calls": len(calls), "good": sum(not c["problems"] for c in calls), "usd": round(sum(c["usd"] for c in calls) / len(calls), 3)}


def main(recordings, spoken_file, typed_file):
    spoken, typed = (json.loads(Path(p).read_text(encoding="utf-8")) for p in (spoken_file, typed_file))
    (WEB / "audio").mkdir(parents=True, exist_ok=True)
    for old in (WEB / "audio").glob("*.mp3"):
        old.unlink()
    noise = {c.name: c.noise_db for c in CALLERS}
    wish = {c.name: c.wish for c in CALLERS}
    shown = []
    # The first call of every caller, and every call that went wrong. The rest is in results/.
    for n, call in enumerate(c for c in spoken if c["run"] == 1 or c["problems"]):
        audio, starts = sound(call, Path(recordings))
        name = f"{n + 1:02d}.mp3"
        mp3(WEB / "audio" / name, audio)
        done = iter(call["tools"])
        turns = []
        for t, at in zip(call["turns"], starts):
            t = {**t, "at": at}
            if "tool" in t:
                t["answer"] = next(done, {}).get("answer")
            turns.append(t)
        shown.append({k: call[k] for k in ("caller", "lang", "run", "order", "problems")} | {"audio": name, "seconds": round(len(audio) / voice.RATE), "turns": turns,
                     "noise_db": noise[call["caller"]], "wish": wish[call["caller"]]})
    data = {"spoken": score(spoken), "typed": score(typed), "callers": len({c["caller"] for c in spoken}), "model": spoken[0]["model"], "calls": shown}
    (WEB / "calls.json").write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(len(shown), "calls,", round(sum(f.stat().st_size for f in (WEB / "audio").iterdir()) / 1e6, 1), "MB of sound")


if __name__ == "__main__":
    main(*sys.argv[1:4])
