from __future__ import annotations

import numpy as np

from livetrans.render import KEY_COLOR, SubtitleBlock, SubtitleRenderer


def _non_background(img) -> int:
    array = np.asarray(img)
    return int(np.any(array != np.array(KEY_COLOR), axis=2).sum())


def test_render_transparent_text() -> None:
    renderer = SubtitleRenderer("Microsoft YaHei UI", 34, 22, 2)
    blocks = [
        SubtitleBlock("こんにちは、元気ですか？", "orig"),
        SubtitleBlock("你好，最近还好吗？", "trans"),
    ]
    img = renderer.render(blocks, 900, 260, "transparent")
    assert img.size == (900, 260)
    assert img.getpixel((2, 2)) == KEY_COLOR
    assert _non_background(img) > 2000
    array = np.asarray(img)
    assert bool((array == 255).all(axis=2).any())


def test_render_bar_style() -> None:
    renderer = SubtitleRenderer("Microsoft YaHei UI", 30, 20, 2)
    img = renderer.render([SubtitleBlock("这是测试字幕", "trans")], 900, 220, "bar")
    assert img.getpixel((2, 2)) == KEY_COLOR
    dark = sum(
        1
        for x in range(300, 600)
        for y in range(100, 210)
        if img.getpixel((x, y))[0] < 20
    )
    assert dark > 5000


def test_render_empty() -> None:
    renderer = SubtitleRenderer("Microsoft YaHei UI", 34, 22, 2)
    img = renderer.render([], 400, 100)
    assert _non_background(img) == 0


def test_wrap_cjk_and_latin() -> None:
    renderer = SubtitleRenderer("Microsoft YaHei UI", 30, 20, 2)
    long_cjk = "这是一句很长的中文字幕" * 5
    lines = renderer._wrap(long_cjk, renderer.trans_font, 300)
    assert len(lines) > 1
    long_en = "this is a fairly long english subtitle line " * 4
    lines_en = renderer._wrap(long_en, renderer.orig_font, 300)
    assert len(lines_en) > 1
    assert all(" " not in line[:1] for line in lines_en)


def test_unknown_font_falls_back() -> None:
    renderer = SubtitleRenderer("Definitely Not A Font", 30, 20, 2)
    img = renderer.render([SubtitleBlock("fallback 测试", "trans")], 600, 160)
    assert _non_background(img) > 100


def test_resize_updates_metrics() -> None:
    renderer = SubtitleRenderer("Microsoft YaHei UI", 30, 20, 2)
    before = renderer.trans_lh
    renderer.resize(44, 26)
    assert renderer.trans_lh > before
