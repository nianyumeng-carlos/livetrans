"""Command line entry point: ``python -m livetrans``."""

from __future__ import annotations

import argparse
import logging
import os
import sys
import threading
import time
from pathlib import Path

from . import __version__
from .config import Config

log = logging.getLogger("livetrans")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="livetrans",
        description="实时电影字幕翻译：系统声音 → Whisper 多语言识别 → 悬浮双语字幕 / SRT",
    )
    p.add_argument("--config", help="配置文件路径（默认 ./config.toml）")
    p.add_argument("--lang", help="源语言：auto（默认，自动识别）或 ja / en / ko / fr 等 Whisper 语言代码")
    p.add_argument("--to", dest="target", help="目标语言：默认 zh-CN；也可用 en / ja / ko / fr / de / es 等")
    p.add_argument("--list-languages", action="store_true", help="列出支持的源语言和目标语言后退出")
    p.add_argument(
        "--provider",
        choices=["auto", "deepseek", "openai", "google", "none"],
        help="翻译引擎（默认 auto：有 API key 用 DeepSeek，否则用免费 Google）",
    )
    p.add_argument("--whisper-model", help="Whisper 模型：auto/small/medium/large-v3/large-v3-turbo")
    p.add_argument("--device", choices=["auto", "cuda", "cpu"], help="推理设备")
    p.add_argument("--compute-type", help="量化类型：float16/int8_float16/int8/float32")
    p.add_argument("--model-dir", help="模型缓存目录（默认 ./models）")
    p.add_argument("--audio-device", help="循环录音设备名的一部分（默认系统输出）")

    p.add_argument("--input", help="离线模式：把视频/音频文件转成 SRT")
    p.add_argument("--srt", help="SRT 输出路径（默认与输入文件同目录）")
    p.add_argument("--mono", dest="bilingual", action="store_false", help="SRT 只写译文")

    p.add_argument("--no-overlay", dest="overlay", action="store_false", help="不显示悬浮字幕，只输出到终端")
    p.add_argument("--no-partial", dest="partial", action="store_false", help="关闭实时预览文本")
    p.add_argument("--no-tray", dest="tray", action="store_false", help="不创建系统托盘图标")
    p.add_argument("--list-devices", action="store_true", help="列出可用的系统声音设备后退出")
    p.add_argument("--test-translate", action="store_true", help="测试翻译接口 / API Key 是否配置成功")
    p.add_argument("--diagnose", action="store_true", help="采集一段音频，检查设备/电平/人声/识别是否正常")
    p.add_argument("--seconds", type=float, default=15.0, help="诊断采集时长（秒，默认 15）")
    p.add_argument("--demo", action="store_true", help="预览字幕悬浮窗效果")
    p.add_argument("-v", "--verbose", action="store_true", help="输出调试日志")
    p.add_argument("--version", action="version", version=f"livetrans {__version__}")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    _ensure_std_streams()
    _setup_logging(args.verbose)
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        pass

    exe_dir = _exe_dir()
    try:
        if args.config:
            cfg = Config.load(args.config)
        elif exe_dir is not None:
            # A packaged exe keeps config.toml (and models/) next to itself,
            # regardless of the working directory it was launched from.
            exe_config = exe_dir / "config.toml"
            if exe_config.is_file():
                cfg = Config.load(exe_config)
            else:
                cfg = Config.load(None)
                cfg.base_dir = exe_dir
                log.warning("未找到 %s，使用默认设置", exe_config)
        else:
            cfg = Config.load(None)
    except Exception as exc:  # noqa: BLE001
        log.error("读取配置失败: %s", exc)
        return 2
    _apply_args(cfg, args)

    if args.list_languages:
        from .languages import list_languages

        print(list_languages())
        return 0

    try:
        from .languages import normalize_source_lang, normalize_target

        cfg.asr.language = normalize_source_lang(cfg.asr.language)
        cfg.translate.target = normalize_target(cfg.translate.target)
    except ValueError as exc:
        log.error("%s", exc)
        return 2

    if args.list_devices:
        from .audio import list_loopback_devices

        print("可用的系统声音（循环录音）设备：")
        for name in list_loopback_devices():
            print("  " + name)
        return 0

    if args.test_translate:
        return _test_translate(cfg)

    if args.demo:
        return _run_demo(cfg)

    # Claim the single-instance slot before the (slow) Whisper load so a
    # second launch answers immediately instead of loading a model first.
    if args.input is None and not args.diagnose and not _acquire_instance_lock():
        _warn_already_running()
        return 0

    from .asr import WhisperEngine

    try:
        asr = WhisperEngine(cfg.asr, cfg.model_path())
    except Exception as exc:  # noqa: BLE001
        log.error("Whisper 模型加载失败: %s", exc)
        return 3
    asr.warmup()

    if args.diagnose:
        return _run_diagnose(cfg, asr, args.seconds)

    if args.input:
        return _run_file(cfg, asr, args)

    return _run_live(cfg, asr, tray=args.tray)


def _run_diagnose(cfg: Config, asr, seconds: float) -> int:  # noqa: ANN001
    import queue as queue_mod
    import threading

    import numpy as np

    from .audio import LoopbackSource

    try:
        source = LoopbackSource(cfg.audio.device, cfg.audio.sample_rate, cfg.audio.chunk_ms)
    except Exception as exc:  # noqa: BLE001
        log.error("打不开录音设备: %s", exc)
        return 4

    print("=" * 60)
    print(f"设备 : {source.device_name}")
    print(f"格式 : {source.device_rate} Hz / {source.channels} ch -> 16 kHz mono")
    print(f"采集 : {seconds:.0f} 秒，请现在播放有台词的部分……")

    # WASAPI loopback blocks while the device is idle (nothing is playing), so
    # read in a worker thread and time out instead of hanging forever.
    chunks: list = []
    errors: list = []
    queue_in: "queue_mod.Queue" = queue_mod.Queue()
    stop = threading.Event()

    def reader() -> None:
        try:
            for audio in source.chunks():
                if stop.is_set():
                    break
                queue_in.put(audio)
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    worker = threading.Thread(target=reader, daemon=True)
    worker.start()

    started = time.monotonic()
    try:
        while time.monotonic() - started < seconds:
            try:
                item = queue_in.get(timeout=0.2)
            except queue_mod.Empty:
                if not chunks and time.monotonic() - started > 3.0:
                    print("\n3 秒内没有采集到音频：设备可能处于空闲（没有声音在播放），")
                    print("或者抓错了输出设备。请确认视频正在播放，再运行一次。")
                    return 5
                continue
            chunks.append(item)
    except KeyboardInterrupt:
        return 0
    finally:
        stop.set()
        source.close()
        worker.join(timeout=1.0)

    if errors:
        print(f"\n采集出错：{errors[0]}")
        return 5
    if not chunks:
        print("没有采集到任何音频。")
        return 5
    audio = np.concatenate(chunks)
    duration = audio.size / cfg.audio.sample_rate
    rms = float(np.sqrt(np.mean(np.square(audio, dtype=np.float64)) + 1e-12))
    peak = float(np.max(np.abs(audio)))
    rms_db = 20 * np.log10(rms + 1e-9)
    peak_db = 20 * np.log10(peak + 1e-9)
    print(f"电平 : 平均 {rms_db:.0f} dBFS / 峰值 {peak_db:.0f} dBFS")

    speech = asr.speech_seconds(audio)
    if speech is not None:
        print(f"人声 : Silero 检出 {speech:.1f}s / {duration:.1f}s（{speech / duration * 100:.0f}%）")

    language = None if cfg.asr.language in {"", "auto"} else cfg.asr.language
    started = time.perf_counter()
    result = asr.transcribe(audio, language=language, timestamps=False, gate=False)
    elapsed = time.perf_counter() - started
    print(
        f"识别 : 用时 {elapsed:.1f}s，语言 {result.language or '?'}"
        f"（p={result.language_probability:.2f}）"
    )
    print(f"文本 : {result.text or '（没有识别出内容）'}")
    print("=" * 60)

    if rms_db < -55:
        print("几乎没声音：确认视频没静音、系统音量正常，并检查上面的设备是否为浏览器实际输出设备。")
        print("可以运行 run.bat --list-devices 查看所有设备，再用 --audio-device 指定。")
    elif speech is not None and speech < 0.5:
        print("几乎没有检测到人声：可能是纯音乐/环境声，或说话声被音乐盖住。")
    elif not result.text:
        print("有声音但没识别出文字：多半是音乐或杂音，可以换一段有人说话的片段再试。")
    else:
        print("音频和识别链路正常。若字幕仍不准，请把这段输出和原台词发给我，我按日语场景继续调。")
    return 0


_instance_lock_handle = None


def _acquire_instance_lock() -> bool:
    """Only one live instance per user session (named Win32 mutex)."""
    global _instance_lock_handle
    if sys.platform != "win32":
        return True
    if _instance_lock_handle is not None:
        return True
    try:
        import ctypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateMutexW.restype = ctypes.c_void_p
        kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p]
        handle = kernel32.CreateMutexW(None, False, "Local\\livetrans-single-instance")
        if not handle:
            return True
        _instance_lock_handle = handle
        return ctypes.get_last_error() != 183  # ERROR_ALREADY_EXISTS
    except Exception:  # noqa: BLE001
        return True


def _warn_already_running() -> None:
    log.warning("livetrans 已经在运行（请查看系统托盘）")
    if getattr(sys, "frozen", False):
        try:
            import ctypes

            ctypes.windll.user32.MessageBoxW(
                None, "livetrans 已在运行，请在系统托盘中查看。", "livetrans", 0x40
            )
        except Exception:  # noqa: BLE001
            pass


# ---------------------------------------------------------------------------
def _run_live(cfg: Config, asr, tray: bool = True) -> int:  # noqa: ANN001
    from dataclasses import replace

    from .pipeline import ConsoleSink, LivePipeline, OverlaySink
    from .translate import make_translator

    if not _acquire_instance_lock():
        _warn_already_running()
        return 0

    translator = make_translator(cfg.translate)
    log.info(
        "whisper=%s (%s/%s)  translate=%s -> %s  lang=%s",
        asr.model_name,
        asr.device,
        asr.compute_type,
        translator.name,
        cfg.translate.target,
        cfg.asr.language,
    )

    if not cfg.overlay.enabled:
        try:
            pipeline = LivePipeline(cfg, asr, translator, ConsoleSink())
        except Exception as exc:  # noqa: BLE001
            log.error("无法打开录音设备: %s", exc)
            log.error("用 `run.bat --list-devices` 查看可用设备，再用 --audio-device 指定")
            return 4
        log.info("按 Ctrl+C 停止")
        pipeline.start()
        try:
            while not pipeline.stop_event.wait(0.5):
                pass
        except KeyboardInterrupt:
            pass
        finally:
            pipeline.stop()
        return 0

    from .overlay import Overlay

    overlay = Overlay(cfg.overlay)
    try:
        pipeline = LivePipeline(cfg, asr, translator, OverlaySink(overlay))
    except Exception as exc:  # noqa: BLE001
        log.error("无法打开录音设备: %s", exc)
        log.error("用 `run.bat --list-devices` 查看可用设备，再用 --audio-device 指定")
        overlay._shutdown()
        return 4

    pause_lock = threading.Lock()

    def toggle_pause() -> None:
        with pause_lock:
            paused = pipeline.toggle_pause()
        overlay.post(("toast", "⏸ 已暂停（Ctrl+Alt+P 继续）" if paused else "▶ 继续"))

    def switch_target(code: str) -> None:
        """Swap the translator for a new target language (all threads)."""
        from .languages import target_label

        if code == cfg.translate.target:
            return
        try:
            new_translator = make_translator(replace(cfg.translate, target=code))
        except Exception as exc:  # noqa: BLE001
            log.warning("切换目标语言失败: %s", exc)
            return
        cfg.translate.target = code
        pipeline.switch_translator(new_translator)
        saved = cfg.save_target(code)
        log.info(
            "target language switched: %s (%s), engine=%s%s",
            target_label(code),
            code,
            new_translator.name,
            "" if saved else " (not saved to config.toml)",
        )
        overlay.post(("clear",))
        overlay.post(("toast", f"目标语言已切换：{target_label(code)}"))

    tray_ctrl = None

    def on_action(action: str) -> None:
        if action == "pause":
            toggle_pause()
        elif action == "quit":
            pipeline.stop()
        if tray_ctrl is not None:
            tray_ctrl.notify_action(action)

    overlay.on_action = on_action

    if tray:
        from .tray import TrayController

        tray_ctrl = TrayController(
            get_target=lambda: cfg.translate.target,
            on_target=switch_target,
            is_paused=pipeline.paused.is_set,
            on_pause=toggle_pause,
            get_show_original=lambda: overlay.show_original,
            on_toggle_original=overlay.toggle_original,
            on_resize=lambda delta: overlay.post(
                ("action", "bigger" if delta > 0 else "smaller")
            ),
            on_quit=lambda: overlay.post(("quit",)),
        )
        if not tray_ctrl.start():
            tray_ctrl = None

    log.info("悬浮字幕已启动：播放视频即可。右键托盘图标切换语言/退出，Ctrl+Alt+P 暂停，Ctrl+Alt+Q 退出")
    pipeline.start()
    try:
        overlay.run()
    except KeyboardInterrupt:
        pass
    finally:
        if tray_ctrl is not None:
            tray_ctrl.stop()
        pipeline.stop()
    return 0


def _run_file(cfg: Config, asr, args) -> int:  # noqa: ANN001
    from .pipeline import transcribe_file
    from .translate import make_translator

    input_path = Path(args.input)
    if not input_path.is_file():
        log.error("找不到输入文件: %s", input_path)
        return 2
    srt_path = (
        Path(args.srt)
        if args.srt
        else input_path.with_name(f"{input_path.stem}.{cfg.translate.target}.srt")
    )
    translator = make_translator(cfg.translate)
    log.info("offline mode: %s -> %s (translate=%s)", input_path, srt_path, translator.name)
    started = time.time()
    count = transcribe_file(
        cfg, asr, translator, input_path, srt_path, bilingual=args.bilingual
    )
    log.info("完成：%d 条字幕，用时 %.1fs", count, time.time() - started)
    print(f"\n字幕已保存到: {srt_path}")
    return 0


def _test_translate(cfg: Config) -> int:
    """Send one sentence through the configured translator and report details."""
    from .translate import key_source, make_translator, resolve_api_key

    requested = (cfg.translate.provider or "auto").strip().lower()
    key = resolve_api_key(cfg.translate)
    effective = requested if requested != "auto" else ("deepseek" if key else "google")
    from .languages import target_label

    print("=" * 56)
    print(f"翻译引擎 : {effective}   (config: provider = {requested})")
    print(f"目标语言 : {cfg.translate.target}（{target_label(cfg.translate.target)}）")
    if effective == "google":
        print("接口地址 : Google 免费翻译接口（无需 Key）")
    else:
        print(f"接口地址 : {cfg.translate.base_url}")
        print(f"模型     : {cfg.translate.model}")
    if key:
        print(f"API Key  : {_mask(key)}   (来源: {key_source(cfg.translate)})")
    else:
        print("API Key  : 未配置")

    if requested in {"deepseek", "openai"} and not key:
        print("-" * 56)
        print("没有找到 API Key。任选一种方式配置后重试：")
        print('  1) 打开 config.toml，在 [translate] 下加一行：api_key = "sk-..."')
        print('  2) 命令行执行：setx DEEPSEEK_API_KEY "sk-..."  （然后重新打开终端）')
        return 5

    print("-" * 56)
    if cfg.translate.target.lower().startswith("ja"):
        sample_lang, sample = "en", "Hello, the weather is lovely today."
    else:
        sample_lang, sample = "ja", "こんにちは、今日はいい天気ですね。"
    print(f"测试句   : {sample}")
    translator = make_translator(cfg.translate)
    result = translator.translate(sample, sample_lang, [])
    if result:
        print(f"翻译结果 : {result}")
        print("=" * 56)
        print("翻译配置可用。")
        return 0
    error = getattr(translator, "last_error", "") or "没有返回内容"
    print("翻译结果 : 失败")
    print(f"错误信息 : {error}")
    print("=" * 56)
    print("请检查：Key 是否复制完整、账户是否有余额、网络能否访问接口地址。")
    return 5


def _mask(key: str) -> str:
    key = key.strip()
    if len(key) <= 10:
        return "***"
    return f"{key[:6]}...{key[-4:]}"


def _run_demo(cfg: Config) -> int:
    from .overlay import Overlay

    overlay = Overlay(cfg.overlay)

    def seed() -> None:
        overlay.post(("line", 1, "こんにちは、元気ですか？", "你好，最近还好吗？"))
        overlay.post(("line", 2, "この映画、とても面白いね。", "这部电影真的很有意思。"))
        overlay.post(("partial", "ちょっと待って、今行くよ…"))

    overlay.root.after(600, seed)
    log.info("预览模式：Ctrl+Alt+Q 退出")
    overlay.run()
    return 0


# ---------------------------------------------------------------------------
def _apply_args(cfg: Config, args: argparse.Namespace) -> None:
    if args.lang:
        cfg.asr.language = args.lang
    if args.target:
        cfg.translate.target = args.target
    if args.provider:
        cfg.translate.provider = args.provider
    if args.whisper_model:
        cfg.asr.model = args.whisper_model
    if args.device:
        cfg.asr.device = args.device
    if args.compute_type:
        cfg.asr.compute_type = args.compute_type
    if args.model_dir:
        cfg.asr.model_dir = args.model_dir
    if args.audio_device:
        cfg.audio.device = args.audio_device
    if not args.overlay:
        cfg.overlay.enabled = False
    if not args.partial:
        cfg.asr.partial = False


def _exe_dir() -> Path | None:
    """Directory of the frozen exe, or None when running from source."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return None


def _ensure_std_streams() -> None:
    """Windowed (--noconsole) builds have no stdout/stderr; give them a sink."""
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")


def _frozen_log_path() -> Path:
    exe_dir = _exe_dir() or Path.cwd()
    try:
        candidate = exe_dir / "livetrans.log"
        with open(candidate, "a", encoding="utf-8"):
            pass
        return candidate
    except OSError:
        pass
    base = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "livetrans"
    base.mkdir(parents=True, exist_ok=True)
    return base / "livetrans.log"


def _setup_logging(verbose: bool) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    root = logging.getLogger()
    root.handlers.clear()
    if getattr(sys, "frozen", False):
        try:
            path = _frozen_log_path()
            fh = logging.FileHandler(path, encoding="utf-8")
            fh.setFormatter(
                logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
            )
            root.addHandler(fh)
        except Exception:  # noqa: BLE001
            pass
    if sys.stdout is not None:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(logging.Formatter("%(asctime)s %(message)s", datefmt="%H:%M:%S"))
        root.addHandler(handler)
    root.setLevel(level)
    logging.getLogger("faster_whisper").setLevel(logging.WARNING)
    logging.getLogger("urllib3").setLevel(logging.WARNING)
    logging.getLogger("httpx").setLevel(logging.WARNING)


if __name__ == "__main__":
    raise SystemExit(main())
