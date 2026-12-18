from __future__ import annotations

import pytest

from livetrans.languages import (
    LANGUAGE_NAMES,
    SOURCE_CODES,
    TARGETS,
    detect_script,
    list_languages,
    normalize_source_lang,
    normalize_target,
    source_label,
    target_prompt_name,
)


def test_whisper_source_codes() -> None:
    assert len(SOURCE_CODES) == 100
    assert {"ja", "en", "ko", "fr", "de", "es", "ru", "zh", "yue"} <= set(SOURCE_CODES)
    assert source_label("ja") == "日语"
    assert source_label("xx") == "xx"
    assert source_label(None) == "外语"


def test_normalize_target_aliases() -> None:
    assert normalize_target("zh-CN") == "zh-CN"
    assert normalize_target("zh") == "zh-CN"
    assert normalize_target("chinese") == "zh-CN"
    assert normalize_target("繁體中文") == "zh-TW"
    assert normalize_target("en") == "en"
    assert normalize_target("English") == "en"
    assert normalize_target("jp") == "ja"
    assert normalize_target("日本語") == "ja"
    assert normalize_target("ko") == "ko"
    assert normalize_target("français") == "fr"
    assert normalize_target("") == "zh-CN"
    assert normalize_target(None) == "zh-CN"
    with pytest.raises(ValueError):
        normalize_target("klingon")


def test_normalize_source_lang() -> None:
    assert normalize_source_lang(None) == "auto"
    assert normalize_source_lang("auto") == "auto"
    assert normalize_source_lang("ja") == "ja"
    assert normalize_source_lang("ja-JP") == "ja"
    assert normalize_source_lang("Japanese") == "ja"
    assert normalize_source_lang("英语") == "en"
    assert normalize_source_lang("yue") == "yue"
    with pytest.raises(ValueError):
        normalize_source_lang("klingon")


def test_targets_are_complete() -> None:
    assert len(TARGETS) >= 25
    for code, target in TARGETS.items():
        assert target.code == code
        assert target.name and target.native
    assert "简体中文" in target_prompt_name("zh-CN")
    assert "English" in target_prompt_name("en")


def test_detect_script() -> None:
    assert detect_script("こんにちは") == "ja"
    assert detect_script("你好，世界") == "zh"
    assert detect_script("안녕하세요") == "ko"
    assert detect_script("Привет") == "cyrillic"
    assert detect_script("Γεια σου") == "greek"
    assert detect_script("مرحبا") == "ar"
    assert detect_script("שלום") == "hebrew"
    assert detect_script("Hello") == "latin"
    assert detect_script("") == "latin"


def test_list_languages_text() -> None:
    text = list_languages()
    assert "简体中文" in text
    assert "日语" in text
    assert "--to" in text
    assert str(len(LANGUAGE_NAMES)) in text
