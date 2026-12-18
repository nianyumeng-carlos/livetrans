"""Dev helper: compare Whisper models on clean / music / noise Japanese audio."""

from __future__ import annotations

import gc
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts.dev_quality_probe import music, read_wav

ROOT = Path(__file__).resolve().parent.parent
REF = (
    "こんにちは。今日はいい天気ですね。この映画は本当に面白かったです。"
    "ちょっと待ってください。すぐ戻ります。東京駅までどうやって行けばいいですか。"
)


def normalize(text: str) -> str:
    for ch in "。、！？!?., \u3000\n":
        text = text.replace(ch, "")
    return text


def cer(ref: str, hyp: str) -> float:
    a, b = normalize(ref), normalize(hyp)
    if not a:
        return 0.0
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1] / len(a)


def run(model_name: str, cases: dict[str, np.ndarray]) -> None:
    from faster_whisper import WhisperModel

    t0 = time.time()
    model = WhisperModel(
        model_name, device="cuda", compute_type="float16", download_root=str(ROOT / "models")
    )
    load_s = time.time() - t0
    print(f"\n### {model_name} (load {load_s:.1f}s)")
    for name, audio in cases.items():
        t = time.perf_counter()
        segs, info = model.transcribe(
            audio, language="ja", beam_size=5, temperature=0.0, vad_filter=False
        )
        text = "".join(s.text for s in segs)
        elapsed = time.perf_counter() - t
        print(
            f"{name:12s} {elapsed:5.2f}s  cer={cer(REF, text):.3f}  {text[:70]}"
        )
    del model
    gc.collect()


def main() -> int:
    speech = read_wav(ROOT / "samples" / "ja_sample.wav")
    bed = music(len(speech) / 16000 + 1)[: len(speech)]
    rng = np.random.default_rng(7)
    noise = rng.normal(0, 1, len(speech)).astype(np.float32)

    cases = {
        "clean": speech,
        "music_low": np.clip(speech + bed * 0.25, -1, 1),
        "music_mid": np.clip(speech + bed * 0.5, -1, 1),
        "music_high": np.clip(speech + bed * 0.9, -1, 1),
        "noise_snr10": np.clip(speech + 0.03 * noise, -1, 1),
        "noise_snr5": np.clip(speech + 0.06 * noise, -1, 1),
    }
    for model_name in ("large-v3-turbo", "large-v3"):
        run(model_name, cases)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
