"""Wiring: audio capture -> VAD -> Whisper -> translation -> subtitles."""

from __future__ import annotations

import itertools
import logging
import queue
import threading
import time
from collections import deque
from dataclasses import replace
from pathlib import Path
from typing import Protocol

import numpy as np

from .asr import AsrResult, WhisperEngine
from .audio import FileSource, LoopbackSource
from .config import Config
from .srt import SrtWriter
from .translate import Translator
from .vad import Chunk, EnergyVAD

log = logging.getLogger(__name__)

# Live preview (partial) cadence bounds, in seconds.
_PARTIAL_INTERVAL_MIN = 0.8
_PARTIAL_INTERVAL_MAX = 2.5


def adaptive_partial_interval(elapsed: float, current: float) -> float:
    """Pick the next partial-ASR interval from the measured latency.

    Fast GPUs get a snappier preview (0.8s); slow machines back off up to 2.5s
    so live previews cannot starve the final transcription.  ``0`` disables
    partials and is left untouched.
    """
    if current <= 0:
        return current
    return round(min(_PARTIAL_INTERVAL_MAX, max(_PARTIAL_INTERVAL_MIN, elapsed * 2.5)), 2)


class Sink(Protocol):
    def line(self, line_id: int, original: str) -> None: ...

    def translation(self, line_id: int, text: str) -> None: ...

    def partial(self, text: str) -> None: ...

    def clear(self) -> None: ...


class ConsoleSink:
    """Prints finalized subtitle pairs to stdout."""

    def __init__(self) -> None:
        self._pending: dict[int, str] = {}

    def line(self, line_id: int, original: str) -> None:
        self._pending[line_id] = original

    def translation(self, line_id: int, text: str) -> None:
        original = self._pending.pop(line_id, "")
        output = f"{original}\n{text}" if text else original
        if output:
            print(output, flush=True)

    def partial(self, text: str) -> None:
        return

    def clear(self) -> None:
        self._pending.clear()


class OverlaySink:
    def __init__(self, overlay) -> None:  # noqa: ANN001
        self.overlay = overlay

    def line(self, line_id: int, original: str) -> None:
        self.overlay.post(("line", line_id, original, ""))

    def translation(self, line_id: int, text: str) -> None:
        if text:
            self.overlay.post(("update", line_id, text))

    def partial(self, text: str) -> None:
        self.overlay.post(("partial", text))

    def clear(self) -> None:
        self.overlay.post(("clear",))


class LivePipeline:
    """Realtime pipeline running in background threads."""

    def __init__(
        self,
        cfg: Config,
        asr: WhisperEngine,
        translator: Translator,
        sink: Sink,
        source: LoopbackSource | None = None,
    ) -> None:
        self.cfg = cfg
        self.asr = asr
        self.translator = translator
        # Bumped by switch_translator(); translations from an older generation
        # are dropped instead of being shown in the wrong target language.
        self._mt_generation = 0
        self.sink = sink
        self.source = source or LoopbackSource(
            cfg.audio.device, cfg.audio.sample_rate, cfg.audio.chunk_ms
        )
        self.vad = EnergyVAD(cfg.vad, cfg.audio.sample_rate)

        self.stop_event = threading.Event()
        self.paused = threading.Event()
        self._asr_busy = threading.Event()
        self._audio_q: queue.Queue = queue.Queue(maxsize=256)
        self._asr_q: queue.Queue = queue.Queue(maxsize=16)
        self._mt_q: queue.Queue = queue.Queue(maxsize=64)

        self._ids = itertools.count(1)
        self._context: deque[tuple[str, str]] = deque(maxlen=max(1, cfg.translate.context_lines))
        self._prompt = ""
        self._last_final_end = -10.0
        self._language = None if cfg.asr.language in {"", "auto"} else cfg.asr.language
        self._lang_votes: dict[str, int] = {}
        self._threads: list[threading.Thread] = []
        self._last_pause_state = False
        self.stats = {"segments": 0, "chars": 0}
        # level monitoring (detects "wrong device / muted video" situations)
        self._level_sum = 0.0
        self._level_count = 0
        self._last_level_warn = 0.0

    # ------------------------------------------------------------------ life
    def start(self) -> None:
        self._threads = [
            threading.Thread(target=self._capture_loop, name="capture", daemon=True),
            threading.Thread(target=self._segment_loop, name="vad", daemon=True),
            threading.Thread(target=self._asr_loop, name="asr", daemon=True),
            threading.Thread(target=self._translate_loop, name="mt", daemon=True),
        ]
        for t in self._threads:
            t.start()
        log.info("listening... (Ctrl+Alt+P pause, Ctrl+Alt+Q quit)")

    def stop(self) -> None:
        if self.stop_event.is_set():
            return
        self.stop_event.set()
        try:
            self.source.close()
        except Exception:  # noqa: BLE001
            pass
        for q in (self._audio_q, self._asr_q, self._mt_q):
            try:
                q.put_nowait(None)
            except queue.Full:
                pass
        for t in self._threads:
            t.join(timeout=2.0)

    def toggle_pause(self) -> bool:
        if self.paused.is_set():
            self.paused.clear()
            log.info("resumed")
        else:
            self.paused.set()
            self.sink.clear()
            log.info("paused")
        return self.paused.is_set()

    def switch_translator(self, translator: Translator) -> None:
        """Swap in a translator for a new target language (thread-safe).

        Bumping the generation drops queued / in-flight results from the old
        translator, and a fresh context keeps old-language translations out
        of the new prompt.
        """
        self.translator = translator
        self._mt_generation += 1
        self._context = deque(maxlen=max(1, self.cfg.translate.context_lines))

    # --------------------------------------------------------------- threads
    def _capture_loop(self) -> None:
        try:
            for audio in self.source.chunks():
                if self.stop_event.is_set():
                    break
                self._track_level(audio)
                try:
                    self._audio_q.put(audio, timeout=0.5)
                except queue.Full:
                    log.debug("audio queue full, dropping chunk")
        except Exception as exc:  # noqa: BLE001
            if not self.stop_event.is_set():
                log.error("audio capture stopped: %s", exc)
        finally:
            try:
                self._audio_q.put_nowait(None)
            except queue.Full:
                pass

    def _track_level(self, audio) -> None:  # noqa: ANN001
        """Warn once in a while when the captured audio is basically silent."""
        self._level_sum += float(np.mean(np.square(audio, dtype=np.float64)))
        self._level_count += 1
        if self._level_count < 1500:  # ~30 s at 20 ms chunks
            return
        mean_sq = self._level_sum / max(1, self._level_count)
        db = 10.0 * np.log10(mean_sq + 1e-12)
        self._level_sum = 0.0
        self._level_count = 0
        now = time.monotonic()
        if db < -52 and self.stats["segments"] == 0 and now - self._last_level_warn > 120:
            self._last_level_warn = now
            log.warning(
                "采集到的声音很小（平均 %.0f dBFS）且还没识别出人声："
                "确认视频没静音、系统音量和输出设备正确（run.bat --list-devices），"
                "或播放一段时间后用 run.bat --diagnose 检查",
                db,
            )
        else:
            log.debug("capture level: %.0f dBFS", db)

    def _segment_loop(self) -> None:
        while not self.stop_event.is_set():
            try:
                item = self._audio_q.get(timeout=0.2)
            except queue.Empty:
                continue
            if item is None:
                break
            paused = self.paused.is_set()
            if paused != self._last_pause_state:
                self.vad.reset()
                self._last_pause_state = paused
            if paused:
                continue
            try:
                chunks = self.vad.feed(item)
            except Exception:  # noqa: BLE001
                log.exception("VAD failed")
                continue
            for chunk in chunks:
                self._dispatch(chunk)

    def _dispatch(self, chunk: Chunk) -> None:
        if chunk.final:
            try:
                self._asr_q.put(("final", chunk), timeout=0.2)
            except queue.Full:
                log.warning("ASR queue full, dropping segment")
        elif (
            self.cfg.asr.partial
            and not self._asr_busy.is_set()
            and self._asr_q.qsize() == 0
        ):
            try:
                self._asr_q.put_nowait(("partial", chunk))
            except queue.Full:
                pass

    def _asr_loop(self) -> None:
        while not self.stop_event.is_set():
            try:
                item = self._asr_q.get(timeout=0.2)
            except queue.Empty:
                continue
            if item is None:
                break
            kind, chunk = item
            self._asr_busy.set()
            started = time.perf_counter()
            # Only give Whisper previous text when the sentence clearly
            # continues (forced cut); otherwise it tends to repeat the prompt.
            prompt = (
                self._prompt
                if kind == "final" and chunk.start - self._last_final_end < 1.5
                else None
            )
            try:
                result = self.asr.transcribe(
                    chunk.audio,
                    language=self._language,
                    beam_size=(
                        self.cfg.asr.partial_beam_size
                        if kind == "partial"
                        else self.cfg.asr.beam_size
                    ),
                    timestamps=False,
                    initial_prompt=prompt,
                )
            except Exception:  # noqa: BLE001
                log.exception("ASR failed")
                continue
            finally:
                self._asr_busy.clear()
            elapsed = time.perf_counter() - started

            if kind == "partial":
                # Adapt the live-preview cadence to how fast this machine is.
                interval = adaptive_partial_interval(elapsed, self.cfg.vad.partial_interval_sec)
                if abs(interval - self.cfg.vad.partial_interval_sec) >= 0.15:
                    log.debug(
                        "partial interval %.2fs -> %.2fs (partial asr %.2fs)",
                        self.cfg.vad.partial_interval_sec,
                        interval,
                        elapsed,
                    )
                    self.cfg.vad.partial_interval_sec = interval

            if not result.text:
                continue
            if (
                kind == "final"
                and self._language is None
                and self.cfg.asr.lock_language
                and result.language
                and chunk.duration >= 0.9
                and result.language_probability >= 0.6
            ):
                self._lang_votes[result.language] = self._lang_votes.get(result.language, 0) + 1
                if self._lang_votes[result.language] >= 2:
                    self._language = result.language
                    log.info(
                        "language locked: %s (p=%.2f)", result.language, result.language_probability
                    )
            if kind == "partial":
                self.sink.partial(result.text)
            else:
                self._emit_final(result, elapsed, chunk)

    def _emit_final(self, result: AsrResult, asr_elapsed: float, chunk: Chunk) -> None:
        line_id = next(self._ids)
        self.stats["segments"] += 1
        self.stats["chars"] += len(result.text)
        self.sink.line(line_id, result.text)
        self._prompt = result.text[-self.cfg.asr.max_context_chars :]
        self._last_final_end = chunk.end
        language = result.language or self._language or "auto"
        context = list(self._context)
        try:
            self._mt_q.put_nowait(
                (line_id, result.text, language, context, asr_elapsed, self._mt_generation)
            )
        except queue.Full:
            log.warning("translation queue full, dropping translation")

    def _translate_loop(self) -> None:
        while not self.stop_event.is_set():
            try:
                item = self._mt_q.get(timeout=0.2)
            except queue.Empty:
                continue
            if item is None:
                break
            line_id, text, language, context, asr_elapsed, generation = item
            started = time.perf_counter()
            try:
                translation = self.translator.translate(text, language, context)
            except Exception:  # noqa: BLE001
                log.exception("translation failed")
                translation = ""
            elapsed = time.perf_counter() - started
            if generation != self._mt_generation:
                log.debug("dropped stale translation for line %s", line_id)
                continue
            if translation:
                self.sink.translation(line_id, translation)
                self._context.append((text, translation))
            log.info(
                "[%s] %s -> %s (asr %.2fs, mt %.2fs)",
                language,
                text,
                translation or "-",
                asr_elapsed,
                elapsed,
            )


# ---------------------------------------------------------------------------
# File mode: transcribe a movie and write an .srt next to it
# ---------------------------------------------------------------------------
def transcribe_file(
    cfg: Config,
    asr: WhisperEngine,
    translator: Translator,
    input_path: str | Path,
    srt_path: str | Path,
    bilingual: bool = True,
) -> int:
    input_path = str(input_path)
    vad_cfg = replace(cfg.vad, max_segment_sec=25.0, partial_interval_sec=0.0)
    vad = EnergyVAD(vad_cfg, cfg.audio.sample_rate)
    source = FileSource(input_path, cfg.audio.sample_rate, chunk_sec=1.0)
    language = None if cfg.asr.language in {"", "auto"} else cfg.asr.language
    prompt = ""
    context: deque[tuple[str, str]] = deque(maxlen=max(1, cfg.translate.context_lines))
    processed = 0

    with SrtWriter(srt_path) as writer:
        try:
            for audio in source.chunks():
                for chunk in vad.feed(audio):
                    if chunk.final:
                        processed, language, prompt = _write_chunk(
                            cfg, asr, translator, writer, chunk, language, prompt, context,
                            bilingual, processed,
                        )
            for chunk in vad.flush():
                processed, language, prompt = _write_chunk(
                    cfg, asr, translator, writer, chunk, language, prompt, context,
                    bilingual, processed,
                )
        finally:
            source.close()
        log.info("wrote %d subtitle lines to %s", writer.count, srt_path)
        return writer.count


def _write_chunk(
    cfg: Config,
    asr: WhisperEngine,
    translator: Translator,
    writer: SrtWriter,
    chunk: Chunk,
    language: str | None,
    prompt: str,
    context: deque[tuple[str, str]],
    bilingual: bool,
    processed: int,
) -> tuple[int, str | None, str]:
    result = asr.transcribe(chunk.audio, language=language, timestamps=True, initial_prompt=prompt)
    if not result.text:
        return processed, language, prompt
    if (
        language is None
        and result.language
        and chunk.duration >= 1.2
        and result.language_probability >= 0.6
    ):
        language = result.language
        log.info("language detected: %s", language)
    src = result.language or language or "auto"
    prompt = (result.text + " " + prompt)[: cfg.asr.max_context_chars]
    for seg in result.segments:
        start = chunk.start + seg.start
        end = min(chunk.end, chunk.start + seg.end)
        if end <= start:
            end = start + 0.8
        translation = translator.translate(seg.text, src, list(context))
        if translation:
            context.append((seg.text, translation))
        if not translation:
            text = seg.text
        elif bilingual:
            text = f"{seg.text}\n{translation}"
        else:
            text = translation
        writer.add(start, end, text)
        processed += 1
        if processed % 20 == 0:
            log.info("progress: %s  %s", _fmt_time(start), seg.text[:40])
    return processed, language, prompt


def _fmt_time(seconds: float) -> str:
    seconds = int(seconds)
    return f"{seconds // 3600:02d}:{(seconds % 3600) // 60:02d}:{seconds % 60:02d}"
