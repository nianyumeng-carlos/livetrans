"""Pillow based subtitle rendering.

Windows/GDI draws Tk canvas text with ClearType subpixel anti-aliasing, which
produces blue/orange fringes on a transparent overlay.  Rendering the text with
Pillow (FreeType, grayscale AA) onto the colour-key background gives clean
edges and a proper outline.

The font is picked from the writing system of each block, so Japanese, Korean,
Thai, Arabic, Hindi ... subtitles use a Windows font that actually has the
glyphs.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .languages import detect_script

KEY_COLOR = (1, 2, 3)  # must match Overlay.bg_key (#010203)

_WHITE = (255, 255, 255)
_ORIG = (201, 206, 216)
_PARTIAL = (142, 150, 163)
_TOAST = (154, 163, 178)
_BAR_FILL = (7, 8, 11)
_BAR_OUTLINE = (58, 60, 70)

_FONT_TABLE = {
    "microsoft yahei ui": ("msyh.ttc", "msyhbd.ttc"),
    "microsoft yahei": ("msyh.ttc", "msyhbd.ttc"),
    "微软雅黑": ("msyh.ttc", "msyhbd.ttc"),
    "yu gothic ui": ("YuGothR.ttc", "YuGothB.ttc"),
    "yu gothic": ("YuGothR.ttc", "YuGothB.ttc"),
    "segoe ui": ("segoeui.ttf", "segoeuib.ttf"),
    "simhei": ("simhei.ttf", "simhei.ttf"),
    "黑体": ("simhei.ttf", "simhei.ttf"),
    "arial": ("arial.ttf", "arialbd.ttf"),
}

# Fonts that ship with Windows 10/11, picked per writing system so that
# Japanese / Korean / Thai / Arabic / Hindi subtitles do not render as tofu.
_SCRIPT_FONTS = {
    "ja": ("YuGothR.ttc", "YuGothB.ttc"),
    "zh": ("msyh.ttc", "msyhbd.ttc"),
    "ko": ("malgun.ttf", "malgunbd.ttf"),
    "th": ("LeelawUI.ttf", "LeelaUIb.ttf"),
    "hi": ("Nirmala.ttf", "NirmalaB.ttf"),
    "ar": ("segoeui.ttf", "segoeuib.ttf"),
    "hebrew": ("segoeui.ttf", "segoeuib.ttf"),
    "greek": ("segoeui.ttf", "segoeuib.ttf"),
    "cyrillic": ("segoeui.ttf", "segoeuib.ttf"),
}


@dataclass
class SubtitleBlock:
    text: str
    kind: str = "orig"  # orig | trans | partial | toast


class SubtitleRenderer:
    def __init__(
        self,
        font_family: str = "Microsoft YaHei UI",
        trans_size: int = 34,
        orig_size: int = 22,
        outline_width: int = 2,
    ) -> None:
        self.family = font_family
        self.trans_size = trans_size
        self.orig_size = orig_size
        self.outline_width = max(0, min(4, int(outline_width)))
        self._fonts_dir = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
        self._regular, self._bold = self._resolve_fonts(font_family)
        self._font_cache: dict[tuple[str, int, bool], ImageFont.FreeTypeFont] = {}
        self.trans_font = self._font_for("latin", trans_size, bold=True)
        self.orig_font = self._font_for("latin", orig_size, bold=False)
        self._update_metrics()

    # ---------------------------------------------------------------- fonts
    def _resolve_fonts(self, family: str) -> tuple[str, str]:
        key = (family or "").strip().lower()
        regular, bold = _FONT_TABLE.get(key, (None, None))
        candidates = [
            (regular, bold),
            ("msyh.ttc", "msyhbd.ttc"),
            ("segoeui.ttf", "segoeuib.ttf"),
        ]
        for reg, bld in candidates:
            if reg and (self._fonts_dir / reg).is_file():
                bold_path = self._fonts_dir / (bld or reg)
                return (
                    str(self._fonts_dir / reg),
                    str(bold_path if bold_path.is_file() else self._fonts_dir / reg),
                )
        return "", ""

    @staticmethod
    def _fallback_font(size: int) -> ImageFont.FreeTypeFont:
        try:
            return ImageFont.load_default(size)
        except TypeError:  # Pillow < 10.1
            return ImageFont.load_default()

    def _path_for(self, script: str, bold: bool) -> str:
        files = _SCRIPT_FONTS.get(script)
        if files:
            reg, bld = files
            for name in ((bld, reg) if bold else (reg, bld)):
                path = self._fonts_dir / name
                if path.is_file():
                    return str(path)
        if bold and self._bold:
            return self._bold
        return self._regular

    def _font_for(self, script: str, size: int, bold: bool) -> ImageFont.FreeTypeFont:
        size = max(10, int(size))
        key = (script, size, bold)
        font = self._font_cache.get(key)
        if font is not None:
            return font
        path = self._path_for(script, bold)
        font = None
        if path:
            try:
                font = ImageFont.truetype(path, size)
            except OSError:
                font = None
        if font is None:
            font = self._fallback_font(size)
        self._font_cache[key] = font
        return font

    def _update_metrics(self) -> None:
        self.trans_ascent, self.trans_descent = self.trans_font.getmetrics()
        self.orig_ascent, self.orig_descent = self.orig_font.getmetrics()
        self.trans_lh = self.trans_ascent + self.trans_descent
        self.orig_lh = self.orig_ascent + self.orig_descent

    def resize(self, trans_size: int, orig_size: int) -> None:
        self.trans_size = trans_size
        self.orig_size = orig_size
        self._font_cache.clear()
        self.trans_font = self._font_for("latin", trans_size, bold=True)
        self.orig_font = self._font_for("latin", orig_size, bold=False)
        self._update_metrics()

    # --------------------------------------------------------------- render
    def render(
        self,
        blocks: list[SubtitleBlock],
        width: int,
        height: int,
        style: str = "transparent",
    ) -> Image.Image:
        img = Image.new("RGB", (width, height), KEY_COLOR)
        if not blocks:
            return img
        draw = ImageDraw.Draw(img)

        pad_h, pad_v = 26, 12
        stroke = self.outline_width
        max_text_w = max(80, width - 2 * pad_h - 2 * stroke - 8)

        rows: list[tuple[str, ImageFont.FreeTypeFont, tuple, int]] = []
        for block in blocks:
            size, fill, gap, bold = self._block_style(block.kind)
            script = detect_script(block.text)
            font = self._font_for(script, size, bold)
            lines = self._wrap(self._display_text(block.text, script), font, max_text_w)
            for i, line in enumerate(lines):
                rows.append((line, font, fill, gap if i == len(lines) - 1 else 2))

        if not rows:
            return img

        line_heights = [
            font.getmetrics()[0] + font.getmetrics()[1] for _, font, _, _ in rows
        ]
        total_h = sum(line_heights) + sum(row[3] for row in rows) - rows[-1][3]
        bottom = height - 10
        top = bottom - total_h
        if top < 0:
            return img
        bar_bottom = top + total_h

        if (style or "").strip().lower() == "bar":
            text_w = max(
                draw.textlength(row[0], font=row[1]) + 2 * stroke for row in rows
            )
            bar_w = max(240, min(width - 8, int(text_w) + 2 * pad_h))
            x1 = (width - bar_w) / 2
            draw.rounded_rectangle(
                (x1, max(0, top - pad_v), x1 + bar_w, min(height - 2, bar_bottom + pad_v)),
                radius=18,
                fill=_BAR_FILL,
                outline=_BAR_OUTLINE,
                width=1,
            )

        y = top
        cx = width / 2
        for (text, font, fill, gap), lh in zip(rows, line_heights):
            ascent, _ = font.getmetrics()
            draw.text(
                (cx, y + ascent),
                text,
                font=font,
                fill=fill,
                anchor="ms",
                stroke_width=stroke,
                stroke_fill=(0, 0, 0),
            )
            y += lh + gap
        return img

    @staticmethod
    def _display_text(text: str, script: str) -> str:
        """Shape Arabic and apply bidi ordering for right-to-left scripts.

        Pillow without libraqm cannot shape complex scripts; the pure-python
        reshaper + bidi algorithm cover Arabic/Persian/Urdu/Hebrew well.
        """
        if script in {"ar", "fa", "ur"}:
            try:
                import arabic_reshaper
                from bidi.algorithm import get_display

                return get_display(arabic_reshaper.reshape(text))
            except ImportError:
                return text
        if script == "hebrew":
            try:
                from bidi.algorithm import get_display

                return get_display(text)
            except ImportError:
                return text
        return text

    def _block_style(self, kind: str) -> tuple[int, tuple, int, bool]:
        """Return (font size, fill colour, gap after block, bold)."""
        if kind == "trans":
            return self.trans_size, _WHITE, 12, True
        if kind == "partial":
            return self.orig_size, _PARTIAL, 6, False
        if kind == "toast":
            return self.orig_size, _TOAST, 6, False
        return self.orig_size, _ORIG, 6, False

    @staticmethod
    def _wrap(text: str, font: ImageFont.FreeTypeFont, max_px: float) -> list[str]:
        text = " ".join((text or "").split())
        if not text:
            return []
        tokens = re.findall(r"[A-Za-z0-9][A-Za-z0-9'’\-\.]*\s*|\s+|.", text)
        lines: list[str] = []
        cur = ""
        cur_w = 0.0
        for token in tokens:
            width = font.getlength(token)
            if cur and cur_w + width > max_px:
                lines.append(cur.rstrip())
                cur, cur_w = "", 0.0
                if token.isspace():
                    continue
            cur += token
            cur_w += width
        if cur.strip():
            lines.append(cur.rstrip())
        return lines
