"""SRT / VTT subtitle file writer."""

from __future__ import annotations

from pathlib import Path


def format_timestamp(seconds: float, sep: str = ",") -> str:
    seconds = max(0.0, float(seconds))
    ms = int(round(seconds * 1000))
    h, rem = divmod(ms, 3_600_000)
    m, rem = divmod(rem, 60_000)
    s, ms = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}{sep}{ms:03d}"


class SrtWriter:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._fh = open(self.path, "w", encoding="utf-8-sig", newline="\n")
        self._index = 0

    def add(self, start: float, end: float, text: str) -> None:
        text = (text or "").strip()
        if not text:
            return
        if end <= start:
            end = start + 1.0
        self._index += 1
        self._fh.write(f"{self._index}\n")
        self._fh.write(f"{format_timestamp(start)} --> {format_timestamp(end)}\n")
        self._fh.write(text.replace("\r", "").replace("\n\n", "\n") + "\n\n")
        self._fh.flush()

    @property
    def count(self) -> int:
        return self._index

    def close(self) -> None:
        try:
            self._fh.close()
        except Exception:  # noqa: BLE001
            pass

    def __enter__(self) -> "SrtWriter":
        return self

    def __exit__(self, *exc) -> None:  # noqa: ANN002
        self.close()
