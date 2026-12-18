"""Subtitle translation backends."""

from __future__ import annotations

import logging
import os
import re
from collections import OrderedDict
from typing import Protocol, Sequence

import requests

from .config import TranslateConfig
from .languages import normalize_target, source_label, target_prompt_name

log = logging.getLogger(__name__)

_SYSTEM_PROMPT = (
    "你是一名资深影视字幕译者。用户会给你一句{src}台词，请翻译成{target}。\n"
    "要求：\n"
    "1. 只输出译文本身，不要解释、不要加引号、不要输出原文。\n"
    "2. 口语化、简洁自然，符合字幕节奏；保留人名、地名和专有名词。\n"
    "3. 参考给出的前文语境理解代词和省略，但只翻译最后一句。\n"
    "4. 如果台词是语气词或无实义内容，给出目标语言中最接近的语气表达。"
)


class Translator(Protocol):
    def translate(self, text: str, src_lang: str, context: Sequence[tuple[str, str]] = ()) -> str:
        ...

    @property
    def name(self) -> str:
        ...


class NullTranslator:
    name = "none"

    def translate(self, text: str, src_lang: str, context: Sequence[tuple[str, str]] = ()) -> str:
        return ""


class GoogleTranslator:
    """Free endpoints used by translate.google.com. No API key required."""

    name = "google"
    _GTX = "https://translate.googleapis.com/translate_a/single"
    _CLIENTS5 = "https://clients5.google.com/translate_a/t"

    def __init__(self, target: str = "zh-CN", timeout: float = 8.0):
        self.target = target
        self.timeout = timeout
        self._session = requests.Session()
        self._session.headers.update(
            {
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
                )
            }
        )
        self._prefer_clients5 = True
        self._disabled_until = 0.0
        self.last_error = ""

    def translate(self, text: str, src_lang: str, context: Sequence[tuple[str, str]] = ()) -> str:
        text = text.strip()
        if not text:
            return ""
        import time

        if time.monotonic() < self._disabled_until:
            self.last_error = "Google 翻译被限流，请稍后再试或改用 DeepSeek"
            return ""
        sl = src_lang if src_lang in {"ja", "en", "auto"} else "auto"
        attempts = (
            [self._via_clients5, self._via_gtx]
            if self._prefer_clients5
            else [self._via_gtx, self._via_clients5]
        )
        last_error = None
        for attempt in attempts:
            ok = False
            for delay in (0.0, 0.25):
                if delay:
                    time.sleep(delay)
                try:
                    result = attempt(text[:1800], sl)
                    if result:
                        self._prefer_clients5 = attempt.__name__ == "_via_clients5"
                        return result
                    ok = True
                    break
                except requests.HTTPError as exc:
                    last_error = exc
                    if exc.response is not None and exc.response.status_code == 429:
                        continue
                    break
                except Exception as exc:  # noqa: BLE001
                    last_error = exc
                    break
            if ok:
                break
        log.debug("google translate failed: %s", last_error)
        self.last_error = f"Google 翻译失败：{last_error}" if last_error else "Google 翻译没有返回内容"
        self._disabled_until = time.monotonic() + 30.0
        if not getattr(self, "_warned", False):
            self._warned = True
            log.warning(
                "免费 Google 翻译暂时被限流，接下来 30 秒只显示原文；"
                "配置 DEEPSEEK_API_KEY 可获得稳定翻译"
            )
        return ""

    def _via_clients5(self, text: str, sl: str) -> str:
        resp = self._session.get(
            self._CLIENTS5,
            params={"client": "dict-chrome-ex", "sl": sl, "tl": self.target, "q": text},
            timeout=self.timeout,
        )
        resp.raise_for_status()
        data = resp.json()
        if isinstance(data, list):
            return "".join(part for part in data if isinstance(part, str)).strip()
        return str(data).strip()

    def _via_gtx(self, text: str, sl: str) -> str:
        resp = self._session.get(
            self._GTX,
            params={"client": "gtx", "sl": sl, "tl": self.target, "dt": "t", "q": text},
            timeout=self.timeout,
        )
        resp.raise_for_status()
        data = resp.json()
        parts = [chunk[0] for chunk in data[0] if chunk and chunk[0]]
        return "".join(parts).strip()


class OpenAICompatTranslator:
    """Any OpenAI-compatible chat completion endpoint (DeepSeek by default)."""

    def __init__(self, cfg: TranslateConfig):
        self.cfg = cfg
        self.target = cfg.target
        self._session = requests.Session()
        base = (cfg.base_url or "").rstrip("/")
        self.url = base + "/chat/completions"
        self.api_key = resolve_api_key(cfg)
        self.name = "deepseek" if "deepseek" in base else "openai"
        self.last_error = ""

    def translate(self, text: str, src_lang: str, context: Sequence[tuple[str, str]] = ()) -> str:
        text = text.strip()
        if not text:
            return ""
        src = source_label(src_lang)
        target = target_prompt_name(self.target)
        system = _SYSTEM_PROMPT.format(src=src, target=target)
        lines = []
        for prev_src, prev_tgt in list(context)[-self.cfg.context_lines :]:
            if prev_tgt:
                lines.append(f"{prev_src}\n=> {prev_tgt}")
            else:
                lines.append(prev_src)
        user = ""
        if lines:
            user += "前文语境（仅供理解）：\n" + "\n".join(lines) + "\n\n"
        user += f"待翻译台词：\n{text}"

        payload = {
            "model": self.cfg.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": self.cfg.temperature,
            "max_tokens": self.cfg.max_tokens,
            "stream": False,
        }
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        try:
            resp = self._session.post(
                self.url, headers=headers, json=payload, timeout=self.cfg.timeout
            )
            resp.raise_for_status()
            data = resp.json()
            content = data["choices"][0]["message"]["content"]
            self.last_error = ""
            return _clean_translation(content)
        except Exception as exc:  # noqa: BLE001
            body = ""
            if isinstance(exc, requests.HTTPError) and exc.response is not None:
                body = exc.response.text[:300]
            self.last_error = f"{exc}" + (f" | {body}" if body else "")
            log.warning("translation API failed: %s %s", exc, body)
            return ""


class CachedTranslator:
    def __init__(self, inner: Translator, size: int = 300):
        self.inner = inner
        self.size = max(0, size)
        self._cache: OrderedDict[tuple[str, str], str] = OrderedDict()

    @property
    def name(self) -> str:
        return self.inner.name

    @property
    def last_error(self) -> str:
        return getattr(self.inner, "last_error", "")

    def translate(self, text: str, src_lang: str, context: Sequence[tuple[str, str]] = ()) -> str:
        key = (src_lang, text.strip())
        if self.size and key in self._cache:
            self._cache.move_to_end(key)
            return self._cache[key]
        result = self.inner.translate(text, src_lang, context)
        if self.size and result:
            self._cache[key] = result
            while len(self._cache) > self.size:
                self._cache.popitem(last=False)
        return result


def resolve_api_key(cfg: TranslateConfig) -> str:
    if cfg.api_key:
        return cfg.api_key.strip()
    for env_name in (cfg.api_key_env, "DEEPSEEK_API_KEY", "OPENAI_API_KEY"):
        if env_name and os.environ.get(env_name):
            return os.environ[env_name].strip()
    return ""


def key_source(cfg: TranslateConfig) -> str:
    """Human readable description of where the key came from."""
    if cfg.api_key:
        return "config.toml"
    for env_name in (cfg.api_key_env, "DEEPSEEK_API_KEY", "OPENAI_API_KEY"):
        if env_name and os.environ.get(env_name):
            return f"环境变量 {env_name}"
    return ""


def make_translator(cfg: TranslateConfig) -> Translator:
    provider = (cfg.provider or "auto").strip().lower()
    if provider == "none":
        return NullTranslator()
    target = normalize_target(cfg.target)
    if target != cfg.target:
        from dataclasses import replace

        cfg = replace(cfg, target=target)
    key = resolve_api_key(cfg)
    if provider == "auto":
        provider = "deepseek" if key else "google"
    if provider == "google":
        return CachedTranslator(GoogleTranslator(cfg.target), cfg.cache_size)
    if provider in {"deepseek", "openai"}:
        if provider == "openai" and cfg.base_url.rstrip("/") == "https://api.deepseek.com":
            cfg = TranslateConfig(**{**cfg.__dict__, "base_url": "https://api.openai.com/v1"})
        if not key:
            log.warning(
                "%s needs an API key (set %s); falling back to Google translate",
                provider,
                cfg.api_key_env,
            )
            return CachedTranslator(GoogleTranslator(cfg.target), cfg.cache_size)
        return CachedTranslator(OpenAICompatTranslator(cfg), cfg.cache_size)
    raise ValueError(f"unknown translation provider: {provider}")


def _clean_translation(text: str) -> str:
    text = (text or "").strip()
    text = re.sub(r"^(译文|翻译|字幕)[:：]\s*", "", text)
    text = text.strip().strip('"“”「」')
    # Models occasionally echo "原文 => 译文" or add a short note.
    text = text.split("\n")[0].strip()
    if text.startswith("=>"):
        text = text[2:].strip()
    return text
