from __future__ import annotations

import threading
import time

import numpy as np

from livetrans.asr import AsrResult, AsrSegment
from livetrans.config import Config
from livetrans.pipeline import LivePipeline, adaptive_partial_interval


class FakeSource:
    sample_rate = 16000

    def __init__(self) -> None:
        self.closed = False

    def chunks(self):
        rate = self.sample_rate
        signal = np.concatenate(
            [
                np.zeros(int(0.4 * rate), np.float32),
                (0.3 * np.sin(2 * np.pi * 220 * np.arange(int(1.6 * rate)) / rate)).astype(np.float32),
                np.zeros(int(0.6 * rate), np.float32),
            ]
        )
        for i in range(0, signal.size, 320):
            if self.closed:
                return
            yield signal[i : i + 320]
            time.sleep(0.002)

    def close(self) -> None:
        self.closed = True


class FakeAsr:
    def __init__(self) -> None:
        self.calls = 0

    def transcribe(self, audio, language=None, beam_size=5, timestamps=False, initial_prompt=None):
        self.calls += 1
        return AsrResult(
            text="テストです",
            language="ja",
            language_probability=0.99,
            segments=[AsrSegment(0.0, 1.0, "テストです")],
            duration=audio.size / 16000,
        )


class FakeTranslator:
    name = "fake"

    def __init__(self) -> None:
        self.contexts: list[list] = []

    def translate(self, text, src_lang, context=()):  # noqa: ANN001
        self.contexts.append(list(context))
        return "这是测试"


class RecordingSink:
    def __init__(self) -> None:
        self.events: list[tuple] = []
        self.lock = threading.Lock()

    def line(self, line_id: int, original: str) -> None:
        with self.lock:
            self.events.append(("line", line_id, original))

    def translation(self, line_id: int, text: str) -> None:
        with self.lock:
            self.events.append(("translation", line_id, text))

    def partial(self, text: str) -> None:
        with self.lock:
            self.events.append(("partial", text))

    def clear(self) -> None:
        pass


def _wait_for(predicate, timeout: float = 5.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(0.02)
    return False


def test_live_pipeline_end_to_end() -> None:
    cfg = Config()
    cfg.asr.partial = False
    cfg.vad.end_silence_ms = 300
    asr = FakeAsr()
    translator = FakeTranslator()
    sink = RecordingSink()
    pipeline = LivePipeline(cfg, asr, translator, sink, source=FakeSource())

    pipeline.start()
    try:
        assert _wait_for(lambda: any(e[0] == "translation" for e in sink.events)), sink.events
    finally:
        pipeline.stop()

    kinds = [e[0] for e in sink.events]
    assert kinds.index("line") < kinds.index("translation")
    line_id = next(e[1] for e in sink.events if e[0] == "line")
    translation = next(e for e in sink.events if e[0] == "translation")
    assert translation[1] == line_id
    assert translation[2] == "这是测试"


def test_adaptive_partial_interval() -> None:
    # fast partial ASR → snappier preview
    assert adaptive_partial_interval(0.05, 1.1) == 0.8
    # slow machine → back off
    assert adaptive_partial_interval(0.8, 1.1) == 2.0
    assert adaptive_partial_interval(3.0, 1.1) == 2.5
    # 0 disables partials and must stay disabled
    assert adaptive_partial_interval(0.1, 0) == 0


def test_pause_clears_sink() -> None:
    cfg = Config()
    cfg.asr.partial = False
    sink = RecordingSink()
    pipeline = LivePipeline(cfg, FakeAsr(), FakeTranslator(), sink, source=FakeSource())
    pipeline.start()
    try:
        assert _wait_for(lambda: any(e[0] == "line" for e in sink.events))
        assert pipeline.toggle_pause() is True
        assert pipeline.toggle_pause() is False
    finally:
        pipeline.stop()


def test_switch_translator_resets_context_and_generation() -> None:
    cfg = Config()
    cfg.translate.context_lines = 3
    old_translator = FakeTranslator()
    pipeline = LivePipeline(cfg, FakeAsr(), old_translator, RecordingSink(), source=FakeSource())
    pipeline._context.append(("古い文", "旧句子"))

    new_translator = FakeTranslator()
    pipeline.switch_translator(new_translator)

    assert pipeline.translator is new_translator
    assert pipeline._mt_generation == 1
    assert len(pipeline._context) == 0
    assert pipeline._context.maxlen == 3

    pipeline.switch_translator(old_translator)
    assert pipeline._mt_generation == 2
