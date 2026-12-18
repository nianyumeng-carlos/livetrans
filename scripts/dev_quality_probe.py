"""Dev helper: probe ASR quality on quiet / music-mixed audio.

Usage: python scripts/dev_quality_probe.py
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from livetrans.asr import WhisperEngine
from livetrans.config import AsrConfig

ROOT = Path(__file__).resolve().parent.parent


def read_wav(path: Path) -> np.ndarray:
    import wave

    with wave.open(str(path), "rb") as fh:
        assert fh.getnchannels() == 1 and fh.getsampwidth() == 2
        data = np.frombuffer(fh.readframes(fh.getnframes()), dtype=np.int16)
    return data.astype(np.float32) / 32768.0


def music(seconds: float, sr: int = 16000) -> np.ndarray:
    """Cheap anime-ish background music: chords + bass + cymbal noise."""
    t = np.arange(int(seconds * sr)) / sr
    out = np.zeros_like(t)
    chords = [(220.0, 277.2, 329.6), (246.9, 311.1, 370.0), (196.0, 246.9, 293.7)]
    for i, chord in enumerate(chords):
        start = i * (seconds / len(chords))
        end = start + seconds / len(chords)
        mask = (t >= start) & (t < end)
        for freq in chord:
            out[mask] += 0.12 * np.sin(2 * np.pi * freq * (t[mask] - start))
    out += 0.08 * np.sin(2 * np.pi * 55 * t)
    beat = np.zeros_like(t)
    for i in range(int(seconds * 2)):
        pos = int(i * sr * 0.5)
        beat[pos : pos + 400] = np.random.default_rng(i).normal(0, 0.25, 400)
    out += beat
    return (out * 0.35).astype(np.float32)


def main() -> int:
    engine = WhisperEngine(AsrConfig(model="large-v3-turbo"), ROOT / "models")
    speech = read_wav(ROOT / "samples" / "ja_sample.wav")

    print("=== normal level ===")
    t0 = time.time()
    r = engine.transcribe(speech, language="ja")
    print(f"{r.text}  ({time.time()-t0:.2f}s)")

    for gain_db in (-12, -20, -28):
        quiet = speech * (10 ** (gain_db / 20))
        r = engine.transcribe(quiet, language="ja")
        print(f"=== {gain_db} dB ===\n{r.text}")

    quiet = speech * (10 ** (-24 / 20))
    boosted = np.clip(quiet * (10 ** (24 / 20)), -1, 1)
    r = engine.transcribe(boosted, language="ja")
    print(f"=== -24 dB then boosted back ===\n{r.text}")

    print("=== music only ===")
    bed = music(8.0) * 0.5
    r = engine.transcribe(bed, language="ja")
    print(f"no vad : {r.text!r}")
    r = engine.transcribe(bed, language="ja")
    print(f"again  : {r.text!r}")

    print("=== speech + music (5 dB SNR-ish) ===")
    mix = np.clip(speech + np.pad(bed, (0, max(0, len(speech) - len(bed))))[: len(speech)] * 0.5, -1, 1)
    r = engine.transcribe(mix, language="ja")
    print(r.text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
