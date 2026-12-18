from __future__ import annotations

import sys
import types
from pathlib import Path

import pytest
from PIL import Image

from livetrans.languages import TARGET_CODES, target_label
from livetrans.tray import TrayController, load_icon_image


class FakeMenuItem:
    def __init__(self, text, action=None, **kwargs) -> None:
        self.text = text
        self.action = action
        self.kwargs = kwargs

    @property
    def submenu(self):
        return self.action if isinstance(self.action, FakeMenu) else None

    def label(self) -> str:
        return self.text(self) if callable(self.text) else self.text


class FakeMenu:
    SEPARATOR = object()

    def __init__(self, *items) -> None:
        self.items = list(items)
        self._generator = items[0] if len(items) == 1 and callable(items[0]) else None

    def expand(self) -> list:
        if self._generator is not None:
            return list(self._generator())
        return self.items


class FakeIcon:
    def __init__(self, name, image, title, menu, **kwargs) -> None:
        self.name = name
        self.image = image
        self.title = title
        self.menu = menu
        self.updates = 0
        self.stopped = False
        self.started = False

    def run_detached(self, setup=None) -> None:
        self.started = True

    def update_menu(self) -> None:
        self.updates += 1

    def stop(self) -> None:
        self.stopped = True


def _fake_pystray():
    module = types.ModuleType("pystray")
    module.Menu = FakeMenu
    module.MenuItem = FakeMenuItem
    module.Icon = FakeIcon
    return module


def _make_controller(state: dict):
    events: list[str] = []

    def switch(code: str) -> None:
        state["target"] = code
        events.append(f"switch:{code}")

    controller = TrayController(
        get_target=lambda: state["target"],
        on_target=switch,
        is_paused=lambda: state["paused"],
        on_pause=lambda: events.append("pause"),
        get_show_original=lambda: state["original"],
        on_toggle_original=lambda: events.append("original"),
        on_resize=lambda delta: events.append(f"resize:{delta}"),
        on_quit=lambda: events.append("quit"),
    )
    return controller, events


def test_tray_menu_structure_and_actions(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "pystray", _fake_pystray())
    state = {"target": "zh-CN", "paused": False, "original": True}
    controller, events = _make_controller(state)

    assert controller.start() is True
    icon = controller._icon
    assert isinstance(icon, FakeIcon)
    assert icon.started is True
    assert icon.image.size == (64, 64)
    assert "livetrans" in icon.title

    items = icon.menu.items
    labels = [
        item.label() if isinstance(item, FakeMenuItem) else item for item in items
    ]
    assert "暂停识别" in labels
    assert "显示原文" in labels
    assert "目标语言" in labels
    assert "退出 livetrans" in labels

    pause_item = next(i for i in items if isinstance(i, FakeMenuItem) and i.label() == "暂停识别")
    assert pause_item.kwargs.get("default") is True
    state["paused"] = True
    assert pause_item.label() == "继续识别"
    pause_item.action(icon, pause_item)
    assert "pause" in events
    assert icon.updates == 1

    original_item = next(i for i in items if isinstance(i, FakeMenuItem) and i.label() == "显示原文")
    assert original_item.kwargs["checked"](original_item) is True
    state["original"] = False
    assert original_item.kwargs["checked"](original_item) is False

    size_menu = next(i for i in items if isinstance(i, FakeMenuItem) and i.label() == "字幕字号").submenu
    big = next(i for i in size_menu.expand() if i.label() == "放大")
    big.action(icon, big)
    assert events[-1] == "resize:2"

    language_item = next(i for i in items if isinstance(i, FakeMenuItem) and i.label() == "目标语言")
    language_items = language_item.submenu.expand()
    assert [i.label().split("  ·  ")[0] for i in language_items] == [
        target_label(code) for code in TARGET_CODES
    ]
    assert len(language_items) == len(TARGET_CODES)
    assert sum(1 for i in language_items if i.kwargs["checked"](i)) == 1
    english = next(i for i in language_items if i.label().startswith("英语"))
    assert english.kwargs["checked"](english) is False
    english.action(icon, english)
    assert state["target"] == "en"
    assert events[-1] == "switch:en"
    assert english.kwargs["checked"](english) is True
    assert icon.updates >= 2

    quit_item = next(i for i in items if isinstance(i, FakeMenuItem) and i.label() == "退出 livetrans")
    quit_item.action(icon, quit_item)
    assert events[-1] == "quit"

    before = icon.updates
    controller.notify_action("pause")
    controller.notify_action("original")
    controller.notify_action("unrelated")
    assert icon.updates == before + 2

    controller.stop()
    assert icon.stopped is True
    controller.stop()  # idempotent


def test_tray_start_falls_back_when_pystray_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "pystray", None)
    controller, _ = _make_controller({"target": "zh-CN", "paused": False, "original": True})
    assert controller.start() is False
    assert controller._icon is None
    controller.stop()  # no icon → no-op


def test_load_icon_image() -> None:
    image = load_icon_image(32)
    assert image.size == (32, 32)
    assert image.mode == "RGBA"
    assert image.getpixel((16, 16))[3] > 0

    from livetrans.tray import asset_dir

    base = asset_dir()
    assert (Path(base) / "livetrans.png").is_file()
    assert (Path(base) / "livetrans.ico").is_file()
    with Image.open(Path(base) / "livetrans.ico") as ico:
        assert max(ico.info.get("sizes", {(16, 16)}))[0] >= 16
