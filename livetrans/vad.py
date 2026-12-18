"""Energy based voice activity detection and streaming segmentation.

The segmenter turns a continuous audio stream into speech chunks that are sent
to Whisper.  It is deliberately dependency free (numpy only) and works on
16 kHz mono float32 audio.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass

import numpy as np

from .config import VadConfig


@dataclass
class Chunk:
    """A piece of audio that should be transcribed."""

    audio: np.ndarray
    start: float  # seconds since stream start
    end: float
    final: bool  # False = provisional preview while the sentence is ongoing

    @property
    def duration(self) -> float:
        return self.end - self.start


class EnergyVAD:
    """Adaptive-threshold VAD with pre-roll, hangover and forced cuts."""

    def __init__(self, cfg: VadConfig, sample_rate: int = 16000) -> None:
        self.cfg = cfg
        self.sr = sample_rate
        self.frame_len = max(1, int(sample_rate * cfg.frame_ms / 1000))
        self.frame_dur = self.frame_len / sample_rate

        self._pending = np.zeros(0, dtype=np.float32)
        self._next_index = 0  # index of the next full frame
        self._pre: deque[tuple[int, np.ndarray]] = deque(
            maxlen=max(1, int(cfg.pre_roll_ms / cfg.frame_ms))
        )

        self._active = False
        self._seg: list[np.ndarray] = []
        self._seg_start = 0.0
        self._last_voiced = 0.0
        self._voiced_run = 0
        self._silence_run = 0
        self._last_partial_at = -1e9

        self._noise_db = -62.0
        self._noise_init = 0

    # ------------------------------------------------------------------ api
    def feed(self, samples: np.ndarray) -> list[Chunk]:
        """Push audio, return chunks that became available."""
        if samples.size == 0:
            return []
        if samples.dtype != np.float32:
            samples = samples.astype(np.float32, copy=False)
        buf = np.concatenate((self._pending, samples)) if self._pending.size else samples
        n_full = buf.size // self.frame_len
        out: list[Chunk] = []
        for i in range(n_full):
            frame = buf[i * self.frame_len : (i + 1) * self.frame_len]
            out.extend(self._push_frame(frame))
        self._pending = buf[n_full * self.frame_len :].copy()
        return out

    def reset(self) -> None:
        """Forget the current segment (used when pausing / seeking)."""
        self._pending = np.zeros(0, dtype=np.float32)
        self._pre.clear()
        self._noise_db = -62.0
        self._noise_init = 0
        self._reset()

    def flush(self) -> list[Chunk]:
        """Finish the current segment at end of stream."""
        if not self._active or not self._seg:
            return []
        end = max(self._last_voiced, self._seg_start) + self.cfg.post_roll_ms / 1000
        end = min(end, self._frame_time(len(self._seg)))
        chunk = self._build_chunk(final=True, end=end)
        self._reset()
        return [chunk] if chunk is not None else []

    # -------------------------------------------------------------- internals
    def _frame_time(self, n_frames: int) -> float:
        return n_frames * self.frame_dur

    def _push_frame(self, frame: np.ndarray) -> list[Chunk]:
        idx = self._next_index
        self._next_index += 1
        now = idx * self.frame_dur

        rms = float(np.sqrt(np.mean(np.square(frame, dtype=np.float64)) + 1e-12))
        db = 20.0 * np.log10(max(rms, 1e-9))
        self._noise_init += 1

        out: list[Chunk] = []
        if not self._active:
            self._pre.append((idx, frame))
            if self._noise_init > 40 and db < self._noise_db + 6:
                self._noise_db = 0.98 * self._noise_db + 0.02 * db
            self._noise_db = float(np.clip(self._noise_db, -72.0, -42.0))

            if self._is_speech(db):
                self._voiced_run += 1
            else:
                self._voiced_run = max(0, self._voiced_run - 1)

            if self._voiced_run >= self.cfg.start_frames:
                self._start_segment(idx)
            return out

        # active segment
        self._seg.append(frame)
        if self._is_speech(db):
            self._last_voiced = now + self.frame_dur
            self._silence_run = 0
        else:
            self._silence_run += 1

        seg_dur = (idx + 1) * self.frame_dur - self._seg_start
        silence = self._silence_run * self.frame_dur
        if silence >= self.cfg.end_silence_ms / 1000:
            end = self._last_voiced + self.cfg.post_roll_ms / 1000
            chunk = self._build_chunk(final=True, end=end)
            self._carry_tail_to_pre()
            self._reset()
            if chunk is not None:
                out.append(chunk)
        elif seg_dur >= self.cfg.max_segment_sec:
            chunk = self._build_chunk(final=True, end=now + self.frame_dur)
            self._reset()
            if chunk is not None:
                out.append(chunk)
            # Keep listening.  If the cut landed on silence we go back to idle
            # instead of emitting a chunk of pure silence to Whisper.
            if self._is_speech(db):
                self._active = True
                self._seg_start = now + self.frame_dur
                self._last_voiced = now + self.frame_dur
                self._last_partial_at = -1e9
            else:
                self._pre.append((idx, frame))
        elif (
            self.cfg.partial_interval_sec > 0
            and seg_dur >= self.cfg.partial_min_sec
            and now - self._last_partial_at >= self.cfg.partial_interval_sec
            and self._silence_run * self.frame_dur < 0.5
        ):
            chunk = self._build_chunk(final=False, end=now + self.frame_dur)
            if chunk is not None:
                out.append(chunk)
                self._last_partial_at = now
        return out

    def _is_speech(self, db: float) -> bool:
        # During the first second use a conservative absolute threshold so that
        # a quiet movie intro does not calibrate the noise floor to silence.
        threshold = max(self._noise_db + self.cfg.start_margin_db, self.cfg.min_db)
        return db > threshold

    def _start_segment(self, idx: int) -> None:
        frames = list(self._pre)
        self._pre.clear()
        if not frames:
            return
        self._active = True
        self._seg = [f for _, f in frames]
        self._seg_start = frames[0][0] * self.frame_dur
        self._last_voiced = idx * self.frame_dur + self.frame_dur
        self._silence_run = 0
        self._voiced_run = 0
        self._last_partial_at = -1e9

    def _build_chunk(self, final: bool, end: float) -> Chunk | None:
        if not self._seg:
            return None
        end = max(end, self._seg_start)
        n = min(len(self._seg), max(3, int(round((end - self._seg_start) / self.frame_dur))))
        audio = np.concatenate(self._seg[:n]).astype(np.float32, copy=False)
        start = self._seg_start
        end = start + audio.size / self.sr
        if end - start < 0.25:
            return None
        return Chunk(audio=audio, start=start, end=end, final=final)

    def _carry_tail_to_pre(self) -> None:
        if not self._pre.maxlen:
            return
        tail = self._seg[-self._pre.maxlen :]
        base = self._next_index - len(tail)
        for i, frame in enumerate(tail):
            self._pre.append((base + i, frame))

    def _reset(self) -> None:
        self._active = False
        self._seg = []
        self._seg_start = 0.0
        self._silence_run = 0
        self._voiced_run = 0
        self._last_partial_at = -1e9
