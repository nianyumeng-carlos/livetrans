"""Dev helper: long continuous Japanese sentence -> VAD -> ASR quality."""

from __future__ import annotations

import asyncio
import subprocess
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from livetrans.asr import WhisperEngine
from livetrans.config import AsrConfig, VadConfig
from livetrans.vad import EnergyVAD

ROOT = Path(__file__).resolve().parent.parent
TEXT = (
    "今日はとても良い天気ですね、こんな日は公園を散歩するのが気持ちいいです、"
    "でも午後から雨が降るそうです、傘を持って出かけたほうがいいかもしれません、"
    "昨日は友達と映画を見に行きました、とても面白い映画でした、"
    "来週もまた見に行きたいと思います"
)


def normalize(text: str) -> str:
    for ch in "。、！？!?., \u3000\n":
        text = text.replace(ch, "")
    return text


def cer(ref: str, hyp: str) -> float:
    a, b = normalize(ref), normalize(hyp)
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1] / max(1, len(a))


def get_audio() -> np.ndarray:
    wav = ROOT / "samples" / "ja_long.wav"
    if not wav.exists():
        mp3 = ROOT / "samples" / "ja_long.mp3"
        import edge_tts

        asyncio.run(edge_tts.Communicate(TEXT, "ja-JP-NanamiNeural").save(str(mp3)))
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-i", str(mp3), "-ar", "16000", "-ac", "1", str(wav)],
            check=True,
        )
    import wave

    with wave.open(str(wav), "rb") as fh:
        data = np.frombuffer(fh.readframes(fh.getnframes()), dtype=np.int16)
    return data.astype(np.float32) / 32768.0


def segments_for(audio: np.ndarray, max_sec: float):
    vad = EnergyVAD(VadConfig(max_segment_sec=max_sec, partial_interval_sec=0.0))
    chunks = []
    for i in range(0, len(audio), 320):
        chunks += vad.feed(audio[i : i + 320])
    chunks += vad.flush()
    return [c for c in chunks if c.final]


def main() -> int:
    audio = get_audio()
    print(f"audio {len(audio)/16000:.1f}s")
    engine = WhisperEngine(AsrConfig(model="large-v3-turbo"), ROOT / "models")
    for max_sec in (8.0, 12.0):
        segs = segments_for(audio, max_sec)
        texts = []
        print(f"\n--- max_segment={max_sec} -> {len(segs)} chunks ---")
        for seg in segs:
            r = engine.transcribe(seg.audio, language="ja")
            print(f"  {seg.start:5.2f}-{seg.end:5.2f} {r.text}")
            texts.append(r.text)
        full = "".join(texts)
        print(f"CER={cer(TEXT, full):.3f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
