"""Configuration loading: defaults <- TOML file <- CLI overrides."""

from __future__ import annotations

import logging
import os
import re
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any

try:  # Python 3.11+
    import tomllib
except ModuleNotFoundError:  # pragma: no cover - Python 3.10
    import tomli as tomllib

log = logging.getLogger(__name__)


@dataclass
class AudioConfig:
    # Substring of the WASAPI loopback device name. "default" = system default output.
    device: str = "default"
    sample_rate: int = 16000
    chunk_ms: int = 20
    # Extra seconds of audio kept before speech starts (handled by the VAD).
    max_capture_seconds: float = 0.0


@dataclass
class VadConfig:
    frame_ms: int = 20
    # A frame is speech when it is this many dB above the adaptive noise floor.
    start_margin_db: float = 9.0
    min_db: float = -48.0
    start_frames: int = 3
    end_silence_ms: int = 380
    pre_roll_ms: int = 300
    post_roll_ms: int = 160
    max_segment_sec: float = 8.0
    partial_min_sec: float = 1.4
    partial_interval_sec: float = 1.1


@dataclass
class AsrConfig:
    model: str = "auto"  # auto | tiny | base | small | medium | large-v3 | large-v3-turbo | path
    device: str = "auto"  # auto | cuda | cpu
    compute_type: str = "auto"  # auto | float16 | int8_float16 | int8 | float32
    model_dir: str = "models"
    language: str = "auto"  # auto | ja | en | ...
    lock_language: bool = True
    beam_size: int = 5
    best_of: int = 5
    partial_beam_size: int = 1
    partial: bool = True
    # Silero VAD pre-check: drops chunks that contain music/noise but no speech
    # (anime BGM, SFX) which otherwise turn into hallucinated subtitles.
    silero_gate: bool = True
    silero_min_speech: float = 0.35
    max_context_chars: int = 120
    cpu_threads: int = 0  # 0 = let CTranslate2 decide


@dataclass
class TranslateConfig:
    provider: str = "auto"  # auto | deepseek | openai | google | none
    target: str = "zh-CN"
    model: str = "deepseek-chat"
    base_url: str = "https://api.deepseek.com"
    api_key_env: str = "DEEPSEEK_API_KEY"
    api_key: str = ""  # optional inline key (prefer env var)
    timeout: float = 10.0
    context_lines: int = 3
    temperature: float = 0.2
    max_tokens: int = 400
    # Cache identical source lines (movies repeat short lines a lot).
    cache_size: int = 300


@dataclass
class OverlayConfig:
    enabled: bool = True
    style: str = "transparent"  # transparent (text + outline) | bar (dark strip)
    outline_width: int = 2  # px of black outline around the text
    font_family: str = "Microsoft YaHei UI"
    trans_size: int = 34
    orig_size: int = 22
    max_lines: int = 2
    width: int = 0  # 0 = 70% of screen width
    bottom_margin: int = 90
    hold_seconds: float = 6.0
    show_original: bool = True
    click_through: bool = True
    opacity: float = 0.94


@dataclass
class Config:
    audio: AudioConfig = field(default_factory=AudioConfig)
    vad: VadConfig = field(default_factory=VadConfig)
    asr: AsrConfig = field(default_factory=AsrConfig)
    translate: TranslateConfig = field(default_factory=TranslateConfig)
    overlay: OverlayConfig = field(default_factory=OverlayConfig)

    # Where the config file lives; used to resolve relative paths.
    base_dir: Path = field(default_factory=Path.cwd)
    # Absolute path of the file this config was loaded from (None = defaults).
    config_path: Path | None = field(default=None, repr=False, compare=False)

    @classmethod
    def load(cls, path: str | os.PathLike | None = None) -> "Config":
        cfg = cls()
        if path:
            p = Path(path).expanduser()
            if not p.is_file():
                raise FileNotFoundError(f"config file not found: {p}")
            cfg.base_dir = p.resolve().parent
            cfg.config_path = p.resolve()
            with open(p, "rb") as f:
                data = tomllib.load(f)
            cfg.merge(data)
        else:
            default = Path.cwd() / "config.toml"
            if default.is_file():
                cfg.base_dir = default.parent
                cfg.config_path = default.resolve()
                with open(default, "rb") as f:
                    cfg.merge(tomllib.load(f))
        return cfg

    def merge(self, data: dict[str, Any]) -> None:
        for section in fields(self):
            name = section.name
            if name == "base_dir":
                continue
            if name not in data:
                continue
            section_obj = getattr(self, name)
            values = data[name]
            if not isinstance(values, dict):
                continue
            valid = {f.name: f for f in fields(section_obj)}
            for key, value in values.items():
                if key not in valid:
                    continue
                setattr(section_obj, key, _coerce(valid[key].type, value))

    def set(self, dotted: str, value: Any) -> None:
        """Set a value like ``asr.model`` from the CLI."""
        section_name, _, key = dotted.partition(".")
        if not key:
            raise ValueError(f"bad override: {dotted!r} (expected section.key)")
        if section_name == "app":
            raise ValueError("no app-level settings yet")
        section_obj = getattr(self, section_name, None)
        if section_obj is None:
            raise ValueError(f"unknown config section: {section_name}")
        if key not in {f.name for f in fields(section_obj)}:
            raise ValueError(f"unknown config key: {dotted}")
        setattr(section_obj, key, value)

    def model_path(self) -> Path:
        p = Path(self.asr.model_dir)
        if not p.is_absolute():
            p = self.base_dir / p
        return p

    def save_target(self, target: str) -> bool:
        """Persist a newly selected target language into the TOML file.

        Only the ``target`` value inside ``[translate]`` is rewritten, so the
        user's comments and every other setting are preserved.  Returns True
        when the value was written (False when there is no config file).
        """
        if self.config_path is None:
            return False
        try:
            with open(self.config_path, encoding="utf-8", newline="") as f:
                text = f.read()
            new_text = set_target_in_toml(text, target)
            if new_text != text:
                with open(self.config_path, "w", encoding="utf-8", newline="") as f:
                    f.write(new_text)
            return True
        except OSError as exc:
            log.warning("无法把目标语言写回配置 %s: %s", self.config_path, exc)
            return False


def set_target_in_toml(text: str, target: str) -> str:
    """Return *text* with ``[translate].target`` set to *target*.

    Comments, formatting and every other key are kept untouched.
    """
    lines = text.splitlines(keepends=True)
    in_translate = False
    header_idx = None
    for i, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            in_translate = stripped == "[translate]"
            if in_translate:
                header_idx = i
            continue
        if in_translate and re.match(r"\s*target\s*=", line):
            body = line.rstrip("\r\n")
            eol = line[len(body):]
            hash_pos = body.find("#")
            comment = ("  " + body[hash_pos:].strip()) if hash_pos >= 0 else ""
            lines[i] = f'target = "{target}"{comment}{eol}'
            return "".join(lines)
    if header_idx is not None:
        if not lines[header_idx].endswith(("\n", "\r")):
            lines[header_idx] += "\n"
        lines.insert(header_idx + 1, f'target = "{target}"\n')
        return "".join(lines)
    if lines and not lines[-1].endswith(("\n", "\r")):
        lines[-1] += "\n"
    sep = "\n" if lines else ""
    return "".join(lines) + f'{sep}[translate]\ntarget = "{target}"\n'


def _coerce(annotation: Any, value: Any) -> Any:
    """Best-effort coercion of TOML/CLI values to the annotated type."""
    if isinstance(annotation, str):
        annotation = {"bool": bool, "int": int, "float": float, "str": str}.get(
            annotation, annotation
        )
    if annotation is bool:
        if isinstance(value, str):
            return value.strip().lower() in {"1", "true", "yes", "on"}
        return bool(value)
    if annotation is int:
        return int(value)
    if annotation is float:
        return float(value)
    if annotation is str:
        return str(value)
    return value
