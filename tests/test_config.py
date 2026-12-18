from __future__ import annotations

from pathlib import Path

import pytest

from livetrans.config import Config, set_target_in_toml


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


def test_set_target_in_toml_keeps_comments_and_layout() -> None:
    text = (
        "# top comment\n"
        "[asr]\n"
        'model = "auto"\n'
        "\n"
        "[translate]\n"
        'provider = "google"\n'
        'target = "zh-CN"  # 默认目标语言\n'
        "\n"
        "[overlay]\n"
        "trans_size = 34\n"
    )
    out = set_target_in_toml(text, "en")
    assert 'target = "en"  # 默认目标语言' in out
    assert out.replace('target = "en"', 'target = "zh-CN"') == text


def test_set_target_in_toml_adds_missing_parts() -> None:
    out = set_target_in_toml('[asr]\nmodel = "auto"\n', "ja")
    assert out == '[asr]\nmodel = "auto"\n\n[translate]\ntarget = "ja"\n'

    out = set_target_in_toml('[translate]\nprovider = "google"\n', "ko")
    assert out == '[translate]\ntarget = "ko"\nprovider = "google"\n'

    assert set_target_in_toml("", "fr") == '[translate]\ntarget = "fr"\n'


def test_save_target_persists_and_keeps_other_settings(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text(
        '# 我的配置\n[asr]\nmodel = "small"\n\n[translate]\nprovider = "google"\ntarget = "zh-CN"\n',
        encoding="utf-8",
    )
    cfg = Config.load(path)
    assert cfg.save_target("ja") is True
    reloaded = Config.load(path)
    assert reloaded.translate.target == "ja"
    assert reloaded.asr.model == "small"
    assert "# 我的配置" in path.read_text(encoding="utf-8")
    # A config built from defaults has no file to write back to.
    assert Config().save_target("en") is False
