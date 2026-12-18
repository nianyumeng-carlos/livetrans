from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from livetrans.config import TranslateConfig
from livetrans.translate import (
    CachedTranslator,
    GoogleTranslator,
    OpenAICompatTranslator,
    _clean_translation,
    make_translator,
    resolve_api_key,
)


class _Handler(BaseHTTPRequestHandler):
    captured: dict = {}

    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(length))
        _Handler.captured = {
            "path": self.path,
            "auth": self.headers.get("Authorization"),
            "body": body,
        }
        payload = {"choices": [{"message": {"content": "译文：你好"}}]}
        data = json.dumps(payload).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args) -> None:  # noqa: ANN002
        return


@pytest.fixture()
def api_base():
    server = HTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/v1"
    finally:
        server.shutdown()


def test_openai_compat_request(api_base: str) -> None:
    cfg = TranslateConfig(base_url=api_base, api_key="sk-test", model="deepseek-chat")
    translator = OpenAICompatTranslator(cfg)
    result = translator.translate("こんにちは", "ja", [("おはよう", "早上好")])
    assert result == "你好"
    captured = _Handler.captured
    assert captured["path"] == "/v1/chat/completions"
    assert captured["auth"] == "Bearer sk-test"
    user_msg = captured["body"]["messages"][1]["content"]
    assert "こんにちは" in user_msg
    assert "早上好" in user_msg
    assert captured["body"]["model"] == "deepseek-chat"
    system_msg = captured["body"]["messages"][0]["content"]
    assert "日语" in system_msg
    assert "简体中文" in system_msg


def test_openai_prompt_follows_target_language(api_base: str) -> None:
    cfg = TranslateConfig(base_url=api_base, api_key="sk-test", model="deepseek-chat", target="en")
    OpenAICompatTranslator(cfg).translate("こんにちは", "ja")
    system_msg = _Handler.captured["body"]["messages"][0]["content"]
    assert "英语" in system_msg
    assert "简体中文" not in system_msg


class _FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self) -> None:
        return

    def json(self):
        return self.payload


class _FakeSession:
    def __init__(self, clients5, gtx):
        self.clients5 = clients5
        self.gtx = gtx
        self.calls: list[str] = []

    def get(self, url, params=None, timeout=None):  # noqa: ANN001
        self.calls.append(url)
        return _FakeResponse(self.clients5 if "clients5" in url else self.gtx)


def test_google_parses_clients5() -> None:
    g = GoogleTranslator("zh-CN")
    g._session = _FakeSession(["你好，", "世界"], ["ignored"])
    assert g.translate("こんにちは世界", "ja") == "你好，世界"
    assert "clients5" in g._session.calls[0]


def test_google_parses_gtx_shape() -> None:
    g = GoogleTranslator("zh-CN")
    g._session = _FakeSession([], [[["你好", "こんにちは", None]], None, "ja"])
    g._prefer_clients5 = False
    assert g.translate("こんにちは", "ja") == "你好"


def test_clean_translation() -> None:
    assert _clean_translation("译文：你好") == "你好"
    assert _clean_translation('"你好"') == "你好"
    assert _clean_translation("你好\n（注：这里只是示例）") == "你好"
    assert _clean_translation("=> 你好") == "你好"


def test_resolve_key_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    cfg = TranslateConfig()
    assert resolve_api_key(cfg) == ""
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-env")
    assert resolve_api_key(cfg) == "sk-env"


def test_auto_falls_back_to_google(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    cfg = TranslateConfig(provider="auto")
    assert make_translator(cfg).name == "google"


def test_auto_uses_deepseek_with_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-env")
    cfg = TranslateConfig(provider="auto")
    assert make_translator(cfg).name == "deepseek"


def test_cache_avoids_duplicate_calls() -> None:
    class Counting:
        name = "counting"

        def __init__(self) -> None:
            self.calls = 0

        def translate(self, text, src_lang, context=()):  # noqa: ANN001
            self.calls += 1
            return "x"

    inner = Counting()
    cached = CachedTranslator(inner, size=10)
    assert cached.translate("a", "ja") == "x"
    assert cached.translate("a", "ja") == "x"
    assert inner.calls == 1
