"""Audio sources: WASAPI loopback capture and media files."""

from __future__ import annotations

import logging
import shutil
import subprocess
import threading
from typing import Iterator, Protocol

import numpy as np

log = logging.getLogger(__name__)


class AudioSource(Protocol):
    sample_rate: int

    def chunks(self) -> Iterator[np.ndarray]: ...

    def close(self) -> None: ...


def list_loopback_devices() -> list[str]:
    """Return human readable names of all WASAPI loopback devices."""
    import pyaudiowpatch as pyaudio

    pa = pyaudio.PyAudio()
    try:
        out = []
        wasapi = pa.get_host_api_info_by_type(pyaudio.paWASAPI)
        default_out = wasapi.get("defaultOutputDevice")
        for info in pa.get_loopback_device_info_generator():
            mark = " (system default)" if info["index"] == default_out else ""
            out.append(f"[{info['index']}] {info['name']}{mark}")
        return out
    finally:
        pa.terminate()


class LoopbackSource:
    """Captures whatever the system is playing (browser, player, ...)."""

    def __init__(self, device: str = "default", sample_rate: int = 16000, chunk_ms: int = 20):
        import pyaudiowpatch as pyaudio  # noqa: F401  (fail fast with a clear error)

        self.sample_rate = sample_rate
        self.chunk_ms = chunk_ms
        self._device_pref = device
        self._pa = None
        self._stream = None
        self.device_index, self.device_name, self.device_rate, self.channels = self._resolve(
            device
        )
        self._resampler = None
        self._queue = None
        self._closed = False
        self._close_lock = threading.RLock()
        self._last_device_check = 0.0

    # ------------------------------------------------------------------ setup
    @staticmethod
    def _resolve(device: str):
        import pyaudiowpatch as pyaudio

        pa = pyaudio.PyAudio()
        try:
            wasapi = pa.get_host_api_info_by_type(pyaudio.paWASAPI)
            default_idx = wasapi["defaultOutputDevice"]
            try:
                default_out = pa.get_device_info_by_index(default_idx)
            except OSError:
                default_out = None
            candidates = list(pa.get_loopback_device_info_generator())
            if not candidates:
                raise RuntimeError(
                    "no WASAPI loopback device found. Is any playback device enabled?"
                )
            chosen = None
            if device and device.lower() != "default":
                needle = device.lower()
                for info in candidates:
                    if needle in info["name"].lower():
                        chosen = info
                        break
                if chosen is None:
                    names = "\n".join(f"  - {c['name']}" for c in candidates)
                    raise RuntimeError(
                        f"no loopback device matches {device!r}. Available:\n{names}"
                    )
            elif default_out is not None:
                for info in candidates:
                    if default_out["name"] in info["name"]:
                        chosen = info
                        break
            if chosen is None:
                chosen = candidates[0]
            return (
                chosen["index"],
                chosen["name"],
                int(chosen["defaultSampleRate"]),
                max(1, int(chosen["maxInputChannels"] or 2)),
            )
        finally:
            pa.terminate()

    # ------------------------------------------------------------------- run
    def chunks(self) -> Iterator[np.ndarray]:
        import queue

        import pyaudiowpatch as pyaudio
        import soxr

        self._pa = pyaudio.PyAudio()
        self._queue = queue.Queue(maxsize=64)
        frames_per_buffer = max(256, int(self.device_rate * self.chunk_ms / 1000))
        self._stream = self._pa.open(
            format=pyaudio.paFloat32,
            channels=self.channels,
            rate=self.device_rate,
            input=True,
            input_device_index=self.device_index,
            frames_per_buffer=frames_per_buffer,
            stream_callback=self._callback,
        )
        self._resampler = soxr.ResampleStream(
            self.device_rate, self.sample_rate, 1, dtype="float32", quality="QQ"
        )
        log.info(
            "capturing loopback: %s (%d Hz, %d ch -> %d Hz mono)",
            self.device_name,
            self.device_rate,
            self.channels,
            self.sample_rate,
        )
        try:
            while not self._closed:
                self._maybe_follow_default()
                try:
                    raw = self._queue.get(timeout=0.2)
                except queue.Empty:
                    continue
                data = np.frombuffer(raw, dtype=np.float32)
                if data.size == 0:
                    continue
                if self.channels > 1:
                    data = data.reshape(-1, self.channels).mean(axis=1)
                out = self._resampler.resample_chunk(data, last=False)
                yield np.asarray(out, dtype=np.float32)
        finally:
            self._shutdown_stream()

    def _callback(self, in_data, frame_count, time_info, status):  # noqa: ANN001, ANN202
        import queue

        try:
            self._queue.put_nowait(in_data)
        except queue.Full:
            pass
        import pyaudiowpatch as pyaudio

        return (None, pyaudio.paContinue)

    def _maybe_follow_default(self) -> None:
        """Switch to the new default output device if the user changed it."""
        if self._device_pref.lower() not in {"", "default"}:
            return
        import time

        now = time.monotonic()
        if now - self._last_device_check < 10.0:
            return
        self._last_device_check = now
        try:
            index, name, rate, channels = self._resolve("default")
        except Exception as exc:  # noqa: BLE001
            log.debug("device check failed: %s", exc)
            return
        if index != self.device_index:
            log.info("默认输出设备变了：%s -> %s，自动切换", self.device_name, name)
            self.device_index = index
            self.device_name = name
            self.device_rate = rate
            self.channels = channels
            self._reopen()

    def _reopen(self) -> None:
        import time

        import pyaudiowpatch as pyaudio
        import soxr

        self._release_stream()
        time.sleep(0.5)
        if self._closed:
            return
        if self._device_pref.lower() in {"", "default"}:
            try:
                (
                    self.device_index,
                    self.device_name,
                    self.device_rate,
                    self.channels,
                ) = self._resolve("default")
            except Exception as exc:  # noqa: BLE001
                log.debug("could not re-resolve default device: %s", exc)
        frames_per_buffer = max(256, int(self.device_rate * self.chunk_ms / 1000))
        self._stream = self._pa.open(
            format=pyaudio.paFloat32,
            channels=self.channels,
            rate=self.device_rate,
            input=True,
            input_device_index=self.device_index,
            frames_per_buffer=frames_per_buffer,
            stream_callback=self._callback,
        )
        self._resampler = soxr.ResampleStream(
            self.device_rate, self.sample_rate, 1, dtype="float32", quality="QQ"
        )
        self._drain_queue()

    def _drain_queue(self) -> None:
        if self._queue is None:
            return
        try:
            while True:
                self._queue.get_nowait()
        except Exception:  # noqa: BLE001
            pass

    def _release_stream(self) -> None:
        """Stop and close the PortAudio stream (never while a read is running)."""
        with self._close_lock:
            try:
                if self._stream is not None:
                    self._stream.stop_stream()
                    self._stream.close()
            except Exception:  # noqa: BLE001
                pass
            self._stream = None

    def _shutdown_stream(self) -> None:
        self._closed = True
        self._release_stream()
        with self._close_lock:
            try:
                if self._pa is not None:
                    self._pa.terminate()
            except Exception:  # noqa: BLE001
                pass
            self._pa = None

    def close(self) -> None:
        self._closed = True
        self._shutdown_stream()


class FileSource:
    """Decodes any media file to 16 kHz mono with ffmpeg."""

    def __init__(self, path: str, sample_rate: int = 16000, chunk_sec: float = 0.5):
        self.path = path
        self.sample_rate = sample_rate
        self.chunk_sec = chunk_sec
        self._proc: subprocess.Popen | None = None
        self._stderr = None

    def chunks(self) -> Iterator[np.ndarray]:
        import tempfile

        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg:
            raise RuntimeError("ffmpeg not found in PATH; install ffmpeg to use file input")
        cmd = [
            ffmpeg,
            "-v",
            "error",
            "-nostdin",
            "-i",
            self.path,
            "-vn",
            "-ac",
            "1",
            "-ar",
            str(self.sample_rate),
            "-f",
            "s16le",
            "-",
        ]
        # A real file instead of a pipe: ffmpeg's stderr can never fill up and
        # dead-lock the decoder on a damaged input file.
        self._stderr = tempfile.TemporaryFile()
        self._proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=self._stderr)
        assert self._proc.stdout is not None
        bytes_per_chunk = int(self.sample_rate * self.chunk_sec) * 2
        try:
            while True:
                raw = self._proc.stdout.read(bytes_per_chunk)
                if not raw:
                    break
                yield np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
        finally:
            if self._proc is not None:
                self._proc.kill()
                err = b""
                try:
                    self._stderr.seek(0)
                    err = self._stderr.read()
                except Exception:  # noqa: BLE001
                    pass
                if err:
                    log.debug("ffmpeg: %s", err.decode("utf-8", "replace").strip()[:500])

    def close(self) -> None:
        if self._proc is not None:
            try:
                self._proc.kill()
            except Exception:  # noqa: BLE001
                pass
