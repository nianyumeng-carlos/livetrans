from __future__ import annotations

import numpy as np
import pytest

from livetrans.config import VadConfig
from livetrans.vad import EnergyVAD

SR = 16000


def tone(seconds: float, amp: float = 0.3, freq: float = 300.0) -> np.ndarray:
    t = np.arange(int(seconds * SR)) / SR
    envelope = 0.6 + 0.4 * np.sin(2 * np.pi * 3.0 * t)
    return (amp * np.sin(2 * np.pi * freq * t) * envelope).astype(np.float32)


def silence(seconds: float) -> np.ndarray:
    return np.zeros(int(seconds * SR), dtype=np.float32)


def feed(vad: EnergyVAD, audio: np.ndarray, chunk: int = 320) -> list:
    out = []
    for i in range(0, len(audio), chunk):
        out.extend(vad.feed(audio[i : i + chunk]))
    return out


def test_detects_two_utterances() -> None:
    vad = EnergyVAD(VadConfig())
    audio = np.concatenate([silence(1.0), tone(2.0), silence(1.0), tone(1.5), silence(1.0)])
    chunks = feed(vad, audio) + vad.flush()
    finals = [c for c in chunks if c.final]
    assert len(finals) == 2
    assert 1.5 <= finals[0].duration <= 2.6
    assert 1.3 <= finals[1].duration <= 2.2
    assert finals[0].start == pytest.approx(0.7, abs=0.15)
    assert finals[1].start == pytest.approx(3.7, abs=0.15)


def test_silence_produces_nothing() -> None:
    vad = EnergyVAD(VadConfig())
    assert feed(vad, silence(3.0)) == []
    assert vad.flush() == []


def test_forced_cut_on_long_speech() -> None:
    cfg = VadConfig(max_segment_sec=3.0, partial_interval_sec=0.0)
    vad = EnergyVAD(cfg)
    chunks = feed(vad, tone(12.0)) + vad.flush()
    finals = [c for c in chunks if c.final]
    assert len(finals) >= 3
    assert all(c.duration <= 3.2 for c in finals)


def test_partial_preview() -> None:
    cfg = VadConfig(partial_min_sec=1.0, partial_interval_sec=0.8, max_segment_sec=10.0)
    vad = EnergyVAD(cfg)
    chunks = feed(vad, tone(3.0))
    partials = [c for c in chunks if not c.final]
    assert partials
    assert partials[-1].duration >= 1.0


def test_reset_drops_current_segment() -> None:
    vad = EnergyVAD(VadConfig(partial_interval_sec=0.0))
    feed(vad, tone(2.0))
    vad.reset()
    assert vad.flush() == []
