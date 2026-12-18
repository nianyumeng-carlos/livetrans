"""Dev helper: synthesise a small bilingual test clip with edge-tts.

Usage: python scripts/dev_make_sample.py
Creates samples/ja_sample.wav and samples/en_sample.wav (16 kHz mono).
"""

from __future__ import annotations

import asyncio
import subprocess
import sys
from pathlib import Path

import edge_tts

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "samples"

JA = [
    ("ja-JP-NanamiNeural", "こんにちは、今日はいい天気ですね。"),
    ("ja-JP-NanamiNeural", "この映画は本当に面白かったです。"),
    ("ja-JP-NanamiNeural", "ちょっと待ってください、すぐ戻ります。"),
    ("ja-JP-KeitaNeural", "東京駅までどうやって行けばいいですか。"),
]
EN = [
    ("en-US-AriaNeural", "Hello, it's a beautiful day today."),
    ("en-US-AriaNeural", "This movie was really interesting."),
    ("en-US-GuyNeural", "Please wait a moment, I'll be right back."),
]


async def synth(lines: list[tuple[str, str]], out_dir: Path) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for i, (voice, text) in enumerate(lines):
        mp3 = out_dir / f"line_{i:02d}.mp3"
        communicate = edge_tts.Communicate(text, voice)
        await communicate.save(str(mp3))
        paths.append(mp3)
    return paths


def build_wav(paths: list[Path], out_path: Path, gap: float = 0.9) -> None:
    """Concatenate clips with silence in between, decode to 16 kHz mono wav."""
    inputs: list[str] = []
    filters: list[str] = []
    for i, p in enumerate(paths):
        inputs += ["-i", str(p)]
        filters.append(
            f"[{i}:a]aresample=16000,aformat=sample_fmts=s16:channel_layouts=mono,"
            f"apad=pad_dur={gap}[a{i}]"
        )
    parts = "".join(f"[a{i}]" for i in range(len(paths)))
    filters.append(f"{parts}concat=n={len(paths)}:v=0:a=1[out]")
    cmd = (
        ["ffmpeg", "-y", "-v", "error"]
        + inputs
        + ["-filter_complex", ";".join(filters), "-map", "[out]", "-ar", "16000", "-ac", "1", str(out_path)]
    )
    subprocess.run(cmd, check=True)


def main() -> int:
    out_dir = OUT / "tts"
    for name, lines in (("ja_sample", JA), ("en_sample", EN)):
        paths = asyncio.run(synth(lines, out_dir / name))
        build_wav(paths, OUT / f"{name}.wav")
        print("wrote", OUT / f"{name}.wav")
    return 0


if __name__ == "__main__":
    sys.exit(main())
