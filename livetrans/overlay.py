"""Always-on-top, click-through subtitle overlay (Tkinter + Win32)."""

from __future__ import annotations

import ctypes
import logging
import queue
import threading
import tkinter as tk
from collections import OrderedDict
from ctypes import wintypes
from dataclasses import dataclass

from PIL import ImageTk

from .config import OverlayConfig
from .render import KEY_COLOR, SubtitleBlock, SubtitleRenderer

log = logging.getLogger(__name__)

# --- Win32 bits -----------------------------------------------------------
GWL_EXSTYLE = -20
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_NOREPEAT = 0x4000
WM_HOTKEY = 0x0312
WM_QUIT = 0x0012

VK = {
    "P": 0x50,
    "O": 0x4F,
    "Q": 0x51,
    "UP": 0x26,
    "DOWN": 0x28,
}
HOTKEYS = {
    "pause": (MOD_CONTROL | MOD_ALT, VK["P"]),
    "original": (MOD_CONTROL | MOD_ALT, VK["O"]),
    "bigger": (MOD_CONTROL | MOD_ALT, VK["UP"]),
    "smaller": (MOD_CONTROL | MOD_ALT, VK["DOWN"]),
    "quit": (MOD_CONTROL | MOD_ALT, VK["Q"]),
}


@dataclass
class SubLine:
    id: int
    original: str
    translation: str = ""


class Overlay:
    """Two-line movie subtitle overlay.

    Thread-safe: call :meth:`post` from worker threads, run :meth:`run` on the
    main thread.
    """

    def __init__(self, cfg: OverlayConfig, on_action=None):
        self.cfg = cfg
        self.on_action = on_action
        self._queue: queue.Queue = queue.Queue()
        self._lines: "OrderedDict[int, SubLine]" = OrderedDict()
        self._partial = ""
        self._toast = ""
        self._last_update = 0.0
        self._running = True
        self._show_original = cfg.show_original
        self._hotkey_tid = 0
        self._hotkey_thread: threading.Thread | None = None

        self._enable_dpi_awareness()
        self.root = tk.Tk()
        self.root.title("livetrans")
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        self.root.configure(bg="#000000")

        self.screen_w = self.root.winfo_screenwidth()
        self.screen_h = self.root.winfo_screenheight()
        self.width = cfg.width or min(1400, int(self.screen_w * 0.66))

        self._renderer = SubtitleRenderer(
            font_family=cfg.font_family,
            trans_size=cfg.trans_size,
            orig_size=cfg.orig_size,
            outline_width=cfg.outline_width,
        )
        self._photo = None
        self._last_image = None
        self.height = self._compute_height()
        self._apply_geometry()

        self.bg_key = "#%02x%02x%02x" % KEY_COLOR
        self.canvas = tk.Canvas(
            self.root,
            width=self.width,
            height=self.height,
            bg=self.bg_key,
            highlightthickness=0,
            bd=0,
        )
        self.canvas.pack(fill="both", expand=True)
        self.root.attributes("-transparentcolor", self.bg_key)

        self.root.update_idletasks()
        if cfg.click_through:
            self._apply_click_through()
        self._install_hotkeys()
        self.show_toast("livetrans 已启动 — Ctrl+Alt+P 暂停 / Ctrl+Alt+Q 退出")
        self.root.after(40, self._poll)

    # ------------------------------------------------------------------ setup
    def _compute_height(self) -> int:
        rows = max(1, self.cfg.max_lines)
        trans_lh = self._renderer.trans_lh
        orig_lh = self._renderer.orig_lh
        return int(rows * (trans_lh + orig_lh + 20) + orig_lh + 72)

    def _apply_geometry(self) -> None:
        x = (self.screen_w - self.width) // 2
        y = self.screen_h - self.cfg.bottom_margin - self.height
        self.root.geometry(f"{self.width}x{self.height}+{x}+{y}")

    @staticmethod
    def _enable_dpi_awareness() -> None:
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:  # noqa: BLE001
            try:
                ctypes.windll.user32.SetProcessDPIAware()
            except Exception:  # noqa: BLE001
                pass

    def _apply_click_through(self) -> None:
        try:
            hwnd = ctypes.windll.user32.GetParent(self.root.winfo_id())
            user32 = ctypes.windll.user32
            user32.GetWindowLongW.restype = ctypes.c_long
            style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
            style |= WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE
            user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style)
            log.info("overlay click-through enabled")
        except Exception as exc:  # noqa: BLE001
            log.warning("could not enable click-through: %s", exc)

    # ------------------------------------------------------------- hotkeys
    def _install_hotkeys(self) -> None:
        self._hotkey_thread = threading.Thread(
            target=self._hotkey_loop, name="hotkeys", daemon=True
        )
        self._hotkey_thread.start()

    def _hotkey_loop(self) -> None:
        self._hotkey_tid = ctypes.windll.kernel32.GetCurrentThreadId()
        user32 = ctypes.windll.user32
        registered = []
        for idx, (action, (mods, vk)) in enumerate(HOTKEYS.items(), start=1):
            if user32.RegisterHotKey(None, idx, mods | MOD_NOREPEAT, vk):
                registered.append(idx)
                self._hotkey_ids = getattr(self, "_hotkey_ids", {})
                self._hotkey_ids[idx] = action
            else:
                log.warning("hotkey %s already taken, skipping", action)
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == WM_HOTKEY:
                action = getattr(self, "_hotkey_ids", {}).get(msg.wParam)
                if action:
                    self.post(("action", action))
        for idx in registered:
            user32.UnregisterHotKey(None, idx)

    # ------------------------------------------------------------------ api
    def post(self, message: tuple) -> None:
        """Queue a message from any thread."""
        self._queue.put(message)

    # ------------------------------------------------------------------ loop
    def run(self) -> None:
        try:
            self.root.mainloop()
        finally:
            self._stop_hotkeys()

    def _poll(self) -> None:
        dirty = False
        try:
            while True:
                msg = self._queue.get_nowait()
                kind = msg[0]
                if kind == "line":
                    _, line_id, original, translation = msg
                    self._lines[line_id] = SubLine(line_id, original, translation)
                    while len(self._lines) > max(1, self.cfg.max_lines):
                        self._lines.popitem(last=False)
                    self._partial = ""
                    self._last_update = self._now()
                    dirty = True
                elif kind == "update":
                    _, line_id, translation = msg
                    line = self._lines.get(line_id)
                    if line is not None:
                        line.translation = translation
                        self._last_update = self._now()
                        dirty = True
                elif kind == "partial":
                    self._partial = msg[1]
                    self._last_update = self._now()
                    dirty = True
                elif kind == "clear":
                    self._lines.clear()
                    self._partial = ""
                    dirty = True
                elif kind == "refresh":
                    dirty = True
                elif kind == "toast":
                    self._toast = msg[1]
                    self._last_update = self._now()
                    dirty = True
                elif kind == "action":
                    self._handle_action(msg[1])
                    if not self._running:
                        return
                    dirty = True
                elif kind == "quit":
                    self._shutdown()
                    return
        except queue.Empty:
            pass

        if self._last_update and self._now() - self._last_update > self.cfg.hold_seconds:
            if self._lines or self._partial:
                self._lines.clear()
                self._partial = ""
                dirty = True
            if self._toast:
                self._toast = ""
                dirty = True
        # Some fullscreen players grab the topmost slot; re-assert periodically.
        if self._now() - getattr(self, "_last_topmost", 0.0) > 5.0:
            self._last_topmost = self._now()
            try:
                self.root.attributes("-topmost", True)
            except Exception:  # noqa: BLE001
                pass
        if dirty:
            self._redraw()
        if self._running:
            self.root.after(40, self._poll)

    def _handle_action(self, action: str) -> None:
        if action == "quit":
            if self.on_action is not None:
                try:
                    self.on_action("quit")
                except Exception as exc:  # noqa: BLE001
                    log.warning("quit handler failed: %s", exc)
            self._shutdown()
            return
        if action == "original":
            self.toggle_original()
        elif action == "bigger":
            self._resize_fonts(+2)
        elif action == "smaller":
            self._resize_fonts(-2)
        if self.on_action is not None:
            try:
                self.on_action(action)
            except Exception as exc:  # noqa: BLE001
                log.warning("action %s failed: %s", action, exc)

    def _resize_fonts(self, delta: int) -> None:
        self.cfg.trans_size = max(16, self.cfg.trans_size + delta)
        self.cfg.orig_size = max(12, self.cfg.orig_size + delta)
        self._renderer.resize(self.cfg.trans_size, self.cfg.orig_size)
        self.height = self._compute_height()
        self.canvas.config(width=self.width, height=self.height)
        self._apply_geometry()
        self._last_update = self._now()

    def _shutdown(self) -> None:
        self._running = False
        try:
            self.root.destroy()
        except Exception:  # noqa: BLE001
            pass

    def _stop_hotkeys(self) -> None:
        if self._hotkey_tid:
            try:
                ctypes.windll.user32.PostThreadMessageW(self._hotkey_tid, WM_QUIT, 0, 0)
            except Exception:  # noqa: BLE001
                pass

    @staticmethod
    def _now() -> float:
        import time

        return time.monotonic()

    # ---------------------------------------------------------------- render
    def _redraw(self) -> None:
        blocks: list[SubtitleBlock] = []
        if self._toast and not self._lines and not self._partial:
            blocks.append(SubtitleBlock(self._toast, 'toast'))
        for line in self._lines.values():
            if self._show_original and line.original:
                blocks.append(SubtitleBlock(line.original, 'orig'))
            if line.translation:
                blocks.append(SubtitleBlock(line.translation, 'trans'))
        if self._partial:
            blocks.append(SubtitleBlock(self._partial, 'partial'))
        if not blocks:
            self.canvas.delete('all')
            self._photo = None
            self._last_image = None
            return

        image = self._renderer.render(blocks, self.width, self.height, self.cfg.style)
        self._last_image = image
        self._photo = ImageTk.PhotoImage(image)
        self.canvas.delete('all')
        self.canvas.create_image(0, 0, image=self._photo, anchor='nw')

    # --------------------------------------------------------------- helpers
    def show_toast(self, text: str) -> None:
        self.post(("toast", text))

    @property
    def show_original(self) -> bool:
        return self._show_original

    def toggle_original(self) -> bool:
        """Flip source-text visibility; safe to call from any thread."""
        self._show_original = not self._show_original
        self._last_update = self._now()
        self.post(("refresh",))
        return self._show_original
