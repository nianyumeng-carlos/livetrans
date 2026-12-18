from __future__ import annotations

from pathlib import Path

from livetrans.srt import SrtWriter, format_timestamp


def test_format_timestamp() -> None:
    assert format_timestamp(0) == "00:00:00,000"
    assert format_timestamp(1.5) == "00:00:01,500"
    assert format_timestamp(3661.234) == "01:01:01,234"
    assert format_timestamp(59.9996) == "00:01:00,000"


def test_write_srt(tmp_path: Path) -> None:
    out = tmp_path / "movie.srt"
    with SrtWriter(out) as writer:
        writer.add(0, 2.5, "こんにちは\n你好")
        writer.add(3, 2, "one line")  # end <= start gets fixed
    content = out.read_text(encoding="utf-8-sig")
    assert content.startswith("1\n00:00:00,000 --> 00:00:02,500\nこんにちは\n你好\n")
    assert "2\n00:00:03,000 --> 00:00:04,000\none line" in content
    assert content.endswith("\n\n")


def test_empty_text_is_skipped(tmp_path: Path) -> None:
    out = tmp_path / "x.srt"
    with SrtWriter(out) as writer:
        writer.add(0, 1, "   ")
        assert writer.count == 0
