"""Whisper speech recognition (faster-whisper / CTranslate2)."""

from __future__ import annotations

import logging
import os
import re
import site
import sys
import threading
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from .config import AsrConfig

log = logging.getLogger(__name__)


_DLL_DIR_HANDLES: list = []


def _cuda_dll_dirs() -> list[Path]:
    """Folders that may contain cuBLAS / cuDNN DLLs.

    Source installs find them in site-packages (``nvidia-*`` wheels).  A
    packaged livetrans.exe looks next to itself instead: a portable ``cuda``
    folder, ``nvidia`` wheels unpacked beside the exe, the ``.venv`` of the
    source checkout it was built from, or ``LIVETRANS_CUDA_DIR``.
    """
    candidates: list[Path] = []
    try:
        bases = site.getsitepackages()
    except Exception:  # noqa: BLE001
        bases = []
    for base in bases:
        for rel in (("nvidia", "cublas", "bin"), ("nvidia", "cudnn", "bin")):
            candidates.append(Path(base).joinpath(*rel))

    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        extra = os.environ.get("LIVETRANS_CUDA_DIR")
        if extra:
            candidates.append(Path(extra))
        rels = (
            ("nvidia", "cublas", "bin"),
            ("nvidia", "cudnn", "bin"),
            ("cublas", "bin"),
            ("cudnn", "bin"),
        )
        for root in (exe_dir / "cuda", exe_dir):
            for rel in rels:
                candidates.append(root.joinpath(*rel))
        venv = exe_dir / ".venv" / "Lib" / "site-packages"
        if venv.is_dir():
            for rel in rels[:2]:
                candidates.append(venv.joinpath(*rel))
    return candidates


def _prepare_cuda_dlls() -> None:
    """Make pip-installed cuBLAS/cuDNN DLLs visible to CTranslate2."""
    for path in _cuda_dll_dirs():
        if not path.is_dir():
            continue
        try:
            # Keep the handle alive: the directory is unregistered on GC.
            _DLL_DIR_HANDLES.append(os.add_dll_directory(str(path)))
        except (OSError, AttributeError):
            pass
        os.environ["PATH"] = str(path) + os.pathsep + os.environ.get("PATH", "")


_prepare_cuda_dlls()

# Whisper likes to hallucinate these on silence / background music.
_HALLUCINATIONS = {
    "ご視聴ありがとうございました",
    "ご視聴ありがとうございました。",
    "最後までご視聴いただきありがとうございました",
    "チャンネル登録お願いします",
    "チャンネル登録よろしくお願いします",
    "おやすみなさい",
    "thank you for watching",
    "thanks for watching",
    "thank you for watching!",
    "please subscribe",
    "subscribe to my channel",
    "subtitles by",
    "amara.org",
}
_HALLUCINATION_RE = re.compile(
    r"(ご視聴|チャンネル登録|字幕(?:by|作成)|thank(s)? (you )?for watching|"
    r"please subscribe|subtitles? by|amara\.org)",
    re.IGNORECASE,
)


@dataclass
class AsrSegment:
    start: float
    end: float
    text: str
    avg_logprob: float = 0.0
    no_speech_prob: float = 0.0


@dataclass
class AsrResult:
    text: str
    language: str
    language_probability: float
    segments: list[AsrSegment] = field(default_factory=list)
    duration: float = 0.0

    def __bool__(self) -> bool:  # empty results are falsy
        return bool(self.text.strip())


class WhisperEngine:
    sample_rate = 16000

    def __init__(self, cfg: AsrConfig, model_dir: Path):
        self.cfg = cfg
        self.model_dir = Path(model_dir)
        self.model_dir.mkdir(parents=True, exist_ok=True)
        self.device = "cpu"
        self.compute_type = "int8"
        self.model_name = cfg.model
        self._lock = threading.Lock()
        self._model = None
        self._vad_options = None
        self._silero_failed = False
        self._load()

    # ------------------------------------------------------------------ model
    def _load(self) -> None:
        from faster_whisper import WhisperModel

        requested_model = (self.cfg.model or "auto").strip()
        device = (self.cfg.device or "auto").strip().lower()
        compute = (self.cfg.compute_type or "auto").strip().lower()

        if device == "auto":
            device = "cuda" if self._cuda_available() else "cpu"
        if compute == "auto":
            compute = "float16" if device == "cuda" else "int8"

        if requested_model == "auto":
            candidates = (
                ["large-v3-turbo", "medium", "small"] if device == "cuda" else ["small", "base"]
            )
        elif requested_model == "turbo":
            candidates = ["large-v3-turbo"]
        else:
            candidates = [requested_model]

        last_error: Exception | None = None
        for name in candidates:
            try:
                log.info("loading whisper model %s (%s/%s)...", name, device, compute)
                self._model = WhisperModel(
                    name,
                    device=device,
                    compute_type=compute,
                    download_root=str(self.model_dir),
                    cpu_threads=int(self.cfg.cpu_threads or 0),
                    num_workers=1,
                )
                self.model_name, self.device, self.compute_type = name, device, compute
                log.info("whisper ready: %s on %s (%s)", name, device, compute)
                return
            except Exception as exc:  # noqa: BLE001
                last_error = exc
                log.warning("could not load %s on %s (%s): %s", name, device, compute, exc)
                if device == "cuda":
                    # Missing CUDA runtime or out of memory: fall back to CPU.
                    device, compute = "cpu", "int8"
                    if requested_model == "auto":
                        candidates = ["small"]
        raise RuntimeError(f"failed to load whisper model: {last_error}") from last_error

    @staticmethod
    def _cuda_available() -> bool:
        try:
            import ctranslate2

            return ctranslate2.get_cuda_device_count() > 0
        except Exception:  # noqa: BLE001
            return False

    def warmup(self) -> None:
        try:
            self.speech_seconds(np.zeros(16000, dtype=np.float32))
            with self._lock:
                segments, _info = self._model.transcribe(
                    np.zeros(16000, dtype=np.float32),
                    language="ja",
                    beam_size=1,
                    vad_filter=False,
                )
                list(segments)
        except Exception as exc:  # noqa: BLE001
            log.debug("warmup failed: %s", exc)

    # ------------------------------------------------------------- inference
    def transcribe(
        self,
        audio: np.ndarray,
        language: str | None = None,
        beam_size: int | None = None,
        timestamps: bool = False,
        initial_prompt: str | None = None,
        gate: bool = True,
    ) -> AsrResult:
        if audio.size == 0 or self._model is None:
            return AsrResult("", language or "", 0.0)
        duration = float(audio.size) / self.sample_rate
        if gate and self.cfg.silero_gate and duration >= 0.8:
            speech = self.speech_seconds(audio)
            if speech is not None and speech < self.cfg.silero_min_speech:
                log.debug("silero: %.2fs speech in %.2fs -> skip", speech, duration)
                return AsrResult("", language or "", 0.0, duration=duration)
        beam = beam_size or self.cfg.beam_size
        with self._lock:
            segments_iter, info = self._model.transcribe(
                audio,
                language=language,
                beam_size=beam,
                best_of=beam,
                temperature=0.0,
                condition_on_previous_text=False,
                initial_prompt=initial_prompt or None,
                vad_filter=False,
                without_timestamps=not timestamps,
                word_timestamps=False,
                no_speech_threshold=0.6,
                compression_ratio_threshold=2.4,
            )
            segments = list(segments_iter)

        texts: list[str] = []
        out: list[AsrSegment] = []
        for seg in segments:
            text = (seg.text or "").strip()
            if not text:
                continue
            if self._is_hallucination(text, getattr(seg, "no_speech_prob", 0.0)):
                log.debug("dropped hallucination: %r", text)
                continue
            texts.append(text)
            out.append(
                AsrSegment(
                    start=float(seg.start),
                    end=float(seg.end),
                    text=text,
                    avg_logprob=float(getattr(seg, "avg_logprob", 0.0) or 0.0),
                    no_speech_prob=float(getattr(seg, "no_speech_prob", 0.0) or 0.0),
                )
            )
        text = " ".join(texts) if self._needs_spaces(info.language) else "".join(texts)
        return AsrResult(
            text=text.strip(),
            language=info.language or (language or ""),
            language_probability=float(getattr(info, "language_probability", 0.0) or 0.0),
            segments=out,
            duration=float(audio.size) / 16000.0,
        )

    # ---------------------------------------------------------------- helpers
    def speech_seconds(self, audio: np.ndarray) -> float | None:
        """Run Silero VAD on the chunk; None when the model is unavailable."""
        if self._silero_failed:
            return None
        try:
            from faster_whisper.vad import VadOptions, get_speech_timestamps
        except Exception as exc:  # noqa: BLE001
            self._silero_failed = True
            log.debug("silero vad unavailable: %s", exc)
            return None
        if self._vad_options is None:
            self._vad_options = VadOptions(
                threshold=0.5,
                min_speech_duration_ms=200,
                min_silence_duration_ms=1000,
                speech_pad_ms=200,
            )
        try:
            regions = get_speech_timestamps(
                audio, self._vad_options, sampling_rate=self.sample_rate
            )
        except Exception as exc:  # noqa: BLE001
            self._silero_failed = True
            log.debug("silero vad failed: %s", exc)
            return None
        return sum(int(r["end"]) - int(r["start"]) for r in regions) / self.sample_rate

    @staticmethod
    def _needs_spaces(language: str | None) -> bool:
        return language not in {"ja", "zh", "ko", "th", "yue"}

    @staticmethod
    def _is_hallucination(text: str, no_speech_prob: float) -> bool:
        norm = text.strip().strip("。.!！?？ ").lower()
        if not norm:
            return True
        if norm in _HALLUCINATIONS and len(norm) <= 40:
            return True
        if _HALLUCINATION_RE.search(text) and (no_speech_prob > 0.25 or len(norm) < 30):
            return True
        # "はい はい はい はい" style loops
        words = text.split()
        if len(words) >= 8 and len(set(words)) <= max(2, len(words) // 6):
            return True
        return False
