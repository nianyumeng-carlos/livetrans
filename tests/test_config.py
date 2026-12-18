from __future__ import annotations

from pathlib import Path

import pytest

from livetrans.config import Config


def test_defaults() -> None:
    cfg = Config()
    assert cfg.asr.language == "auto"
    assert cfg.translate.target == "zh-CN"
    assert cfg.overlay.enabled is True


def test_load_toml(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text(
        """
[asr]
model = "small"
partial = false

[translate]
provider = "google"
target = "zh-TW"

[overlay]
trans_size = 40
bottom_margin = 120
""",
        encoding="utf-8",
    )
    cfg = Config.load(path)
    assert cfg.asr.model == "small"
    assert cfg.asr.partial is False
    assert cfg.translate.provider == "google"
    assert cfg.translate.target == "zh-TW"
    assert cfg.overlay.trans_size == 40
    assert cfg.base_dir == tmp_path.resolve()


def test_unknown_keys_ignored(tmp_path: Path) -> None:
    path = tmp_path / "c.toml"
    path.write_text("[asr]\nnot_a_key = 1\n[nope]\nx = 1\n", encoding="utf-8")
    cfg = Config.load(path)
    assert cfg.asr.model == "auto"


def test_set_override() -> None:
    cfg = Config()
    cfg.set("asr.language", "ja")
    cfg.set("translate.target", "zh-CN")
    assert cfg.asr.language == "ja"
    with pytest.raises(ValueError):
        cfg.set("asr.unknown", 1)
    with pytest.raises(ValueError):
        cfg.set("bad", 1)


def test_model_path_relative_to_config(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text('[asr]\nmodel_dir = "models"\n', encoding="utf-8")
    cfg = Config.load(path)
    assert cfg.model_path() == tmp_path.resolve() / "models"
