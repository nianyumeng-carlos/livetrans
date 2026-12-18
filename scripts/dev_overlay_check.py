"""Dev helper: check the overlay window and dump the rendered image."""

from __future__ import annotations

import ctypes
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from livetrans.config import OverlayConfig
from livetrans.overlay import Overlay

GWL_EXSTYLE = -20
WS_EX_TRANSPARENT = 0x00000020


def main() -> int:
    style = sys.argv[1] if len(sys.argv) > 1 else "transparent"
    ov = Overlay(OverlayConfig(style=style), on_action=lambda a: print("action:", a))
    ov.post(("line", 1, "こんにちは、元気ですか？", "你好，最近还好吗？"))
    ov.post(("line", 2, "この映画はとても面白いですね。", "这部电影真的很有意思。"))
    ov.post(("partial", "ちょっと待って、今行くよ…"))

    for _ in range(20):
        ov.root.update()
        time.sleep(0.02)

    items = ov.canvas.find_all()
    image = ov._last_image
    print("style:", style)
    print("canvas items:", len(items), "kinds:", [ov.canvas.type(i) for i in items])
    print("window geometry:", ov.root.geometry())
    if image is not None:
        out = Path(__file__).parent.parent / "samples" / f"render_{style}.png"
        image.save(out)
        print("rendered image:", image.size, "->", out)

    hwnd = ctypes.windll.user32.GetParent(ov.root.winfo_id())
    style_bits = ctypes.windll.user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
    print(
        f"hwnd={hwnd} exstyle=0x{style_bits & 0xFFFFFFFF:08X} "
        f"transparent={bool(style_bits & WS_EX_TRANSPARENT)}"
    )

    ov._shutdown()
    return 0 if image is not None and len(items) == 1 else 1


if __name__ == "__main__":
    raise SystemExit(main())
