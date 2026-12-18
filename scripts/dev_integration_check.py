"""Dev helper: full live pipeline + overlay, dumps the rendered overlay image."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from livetrans.asr import WhisperEngine
from livetrans.audio import FileSource
from livetrans.config import Config
from livetrans.overlay import Overlay
from livetrans.pipeline import LivePipeline, OverlaySink
from livetrans.translate import make_translator


def main() -> int:
    cfg = Config()
    cfg.overlay.hold_seconds = 30
    cfg.translate.provider = "google"
    asr = WhisperEngine(cfg.asr, cfg.model_path())
    translator = make_translator(cfg.translate)
    overlay = Overlay(cfg.overlay)
    source = FileSource(str(Path(__file__).parent.parent / "samples" / "ja_sample.wav"))
    pipeline = LivePipeline(cfg, asr, translator, OverlaySink(overlay), source=source)
    pipeline.start()

    result: dict = {}

    def check() -> None:
        image = overlay._last_image
        if image is not None:
            out = Path(__file__).parent.parent / "samples" / "integration_overlay.png"
            image.save(out)
            result["image"] = str(out)
        result["items"] = len(overlay.canvas.find_all())
        print("canvas items:", result["items"], "image saved:", result.get("image"))
        overlay._shutdown()

    overlay.root.after(12000, check)
    overlay.run()
    pipeline.stop()
    return 0 if result.get("items") == 1 else 1


if __name__ == "__main__":
    raise SystemExit(main())
