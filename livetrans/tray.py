"""System-tray icon with a right-click menu for the live subtitle overlay.

The tray runs on its own thread (``pystray.Icon.run_detached``) while Tk keeps
the main thread.  Menu callbacks therefore only call thread-safe helpers:
pipeline events, translator swaps and ``Overlay.post`` messages.
"""

from __future__ import annotations

import logging
import sys
from collections.abc import Callable
from pathlib import Path

from PIL import Image

from .languages import TARGET_CODES, TARGETS, target_label

log = logging.getLogger(__name__)


def asset_dir() -> Path:
    """Directory holding bundled data files (also inside a PyInstaller exe)."""
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return Path(base) / "assets"
    return Path(__file__).resolve().parent.parent / "assets"


def load_icon_image(size: int = 64) -> Image.Image:
    path = asset_dir() / "livetrans.ico"
    try:
        with Image.open(path) as img:
            return img.convert("RGBA").resize((size, size), Image.Resampling.LANCZOS)
    except Exception as exc:  # noqa: BLE001
        log.debug("tray icon image unavailable (%s), using a plain square", exc)
        return Image.new("RGBA", (size, size), (37, 99, 235, 255))


class TrayController:
    """Owns the tray icon and its right-click menu.

    Callbacks (all optional, keyword-only):

    ``get_target`` / ``on_target(code)``
        Current target language code and the switch handler.
    ``is_paused`` / ``on_pause()``
        Pipeline pause state and toggle handler.
    ``get_show_original`` / ``on_toggle_original()``
        Whether source text is currently shown and its toggle handler.
    ``on_resize(delta)``
        Change subtitle font size (+2 / -2).
    ``on_quit()``
        Ask the application to exit.
    """

    def __init__(
        self,
        *,
        get_target: Callable[[], str],
        on_target: Callable[[str], None],
        is_paused: Callable[[], bool],
        on_pause: Callable[[], None],
        get_show_original: Callable[[], bool],
        on_toggle_original: Callable[[], None],
        on_resize: Callable[[int], None],
        on_quit: Callable[[], None],
    ) -> None:
        self._get_target = get_target
        self._on_target = on_target
        self._is_paused = is_paused
        self._on_pause = on_pause
        self._get_show_original = get_show_original
        self._on_toggle_original = on_toggle_original
        self._on_resize = on_resize
        self._on_quit = on_quit
        self._pystray = None
        self._icon = None

    # ------------------------------------------------------------------ life
    def start(self) -> bool:
        try:
            import pystray
        except Exception as exc:  # noqa: BLE001
            log.warning("system tray is not available: %s", exc)
            return False

        self._pystray = pystray
        menu = pystray.Menu(
            pystray.MenuItem("livetrans 实时字幕", None, enabled=False),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(self._pause_label, self._pause, default=True),
            pystray.MenuItem(
                "显示原文",
                self._toggle_original,
                checked=lambda item: bool(self._get_show_original()),
            ),
            pystray.MenuItem(
                "字幕字号",
                pystray.Menu(
                    pystray.MenuItem("放大", lambda icon, item: self._resize(2)),
                    pystray.MenuItem("缩小", lambda icon, item: self._resize(-2)),
                ),
            ),
            pystray.MenuItem("目标语言", pystray.Menu(self._language_items)),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("退出 livetrans", self._quit),
        )
        self._icon = pystray.Icon(
            "livetrans", load_icon_image(), "livetrans 实时字幕翻译", menu
        )
        self._icon.run_detached()
        log.info("tray icon started")
        return True

    def stop(self) -> None:
        icon, self._icon = self._icon, None
        if icon is not None:
            try:
                icon.stop()
            except Exception as exc:  # noqa: BLE001
                log.debug("tray stop failed: %s", exc)

    # ------------------------------------------------------------------ menu
    def _pause_label(self, item) -> str:  # noqa: ANN001
        return "继续识别" if self._is_paused() else "暂停识别"

    def _language_items(self):
        pystray = self._pystray
        items = []
        for code in TARGET_CODES:
            target = TARGETS[code]
            label = target_label(code)
            if target.native != target.name:
                label = f"{label}  ·  {target.native}"
            items.append(
                pystray.MenuItem(
                    label,
                    self._make_switch(code),
                    checked=lambda item, code=code: self._get_target() == code,
                    radio=True,
                )
            )
        return items

    def _make_switch(self, code: str):
        def switch(icon, item) -> None:  # noqa: ANN001
            self._switch(code)

        return switch

    # -------------------------------------------------------------- handlers
    def _refresh(self) -> None:
        icon = self._icon
        if icon is not None:
            try:
                icon.update_menu()
            except Exception as exc:  # noqa: BLE001
                log.debug("tray menu refresh failed: %s", exc)

    def _pause(self, icon, item) -> None:  # noqa: ANN001
        self._on_pause()
        self._refresh()

    def _toggle_original(self, icon, item) -> None:  # noqa: ANN001
        self._on_toggle_original()
        self._refresh()

    def _resize(self, delta: int) -> None:
        self._on_resize(delta)

    def _switch(self, code: str) -> None:
        try:
            self._on_target(code)
        except Exception:  # noqa: BLE001
            log.exception("failed to switch target language to %s", code)
        finally:
            self._refresh()

    def _quit(self, icon, item) -> None:  # noqa: ANN001
        self._on_quit()
        self._refresh()

    # -------------------------------------------------------------- hotkeys
    def notify_action(self, action: str) -> None:
        """Called after overlay hotkey actions changed shared state."""
        if action in {"pause", "original"}:
            self._refresh()
