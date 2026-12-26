"""Command line entry points. With no action, launches the desktop app."""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from . import __version__


def _utf8_stdout() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def _add_asr_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("wav", type=Path, help="16 kHz mono PCM WAV（也接受其它采样率，会重采样）")
    parser.add_argument("--realtime", action="store_true", help="按 100 ms 音频块模拟实时输入")
    parser.add_argument("--models-dir", type=Path, default=None)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="yuliu",
        description="语流 — 离线、实时的光标旁语音输入。无参数启动桌面应用。",
    )
    parser.add_argument("--version", action="version", version=f"yuliu {__version__}")
    parser.add_argument("--update-token", default="", help=argparse.SUPPRESS)
    parser.add_argument("--list-devices", action="store_true", help="列出可用的音频输入设备")
    parser.add_argument("--diagnose", action="store_true", help="显示模型、权限与设备的只读诊断")
    parser.add_argument("--transcribe", type=Path, metavar="WAV", help="离线转写一个 WAV 文件（诊断用）")
    parser.add_argument("--asr-mode", choices=("default", "sensevoice", "dual"), help="指定转写模式，未指定时沿用桌面设置")
    parser.add_argument("--benchmark", type=Path, metavar="WAV", help="测量一个 WAV 的流式识别耗时并输出 JSON")
    parser.add_argument("--realtime", action="store_true", help="配合 --transcribe/--benchmark 模拟实时喂音频")
    parser.add_argument("--models-dir", type=Path, default=None, help="覆盖默认模型目录")
    parser.add_argument("--background", action="store_true", help="启动桌面应用但不显示主窗口，留在托盘/后台（配合开机自启）")
    return parser


def _paths(models_override):
    from .paths import AppPaths
    paths = AppPaths.default()
    if models_override is not None:
        from dataclasses import replace
        paths = replace(paths, models_dir=models_override.expanduser().resolve())
    return paths


def _run_transcribe(args) -> int:
    import queue
    import threading
    from .asr import AsrUnavailable, MultiAsr, StreamingAsr, read_wav_16k
    from .bundled_models import prepare_bundled
    from .config import ConfigStore
    paths = _paths(args.models_dir)
    mode = args.asr_mode or ConfigStore(paths.config_file).load().asr_mode
    try:
        samples = read_wav_16k(args.transcribe)
        prepare_bundled(paths.models_dir)
        asr = StreamingAsr(paths.models_dir) if mode == "default" else MultiAsr(paths.models_dir, mode=mode)
        asr.load()
        if not args.realtime:
            print(asr.transcribe_samples(samples, feed_blocks=True))
            return 0
        audio, sentinel, cancel = queue.Queue(), object(), threading.Event()
        finished = threading.Event()

        def output(event):
            print(event.text, flush=True)
            if event.final:
                finished.set()

        worker = asr.start_worker(generation=1, audio_queue=audio, sentinel=sentinel,
                                  cancel_event=cancel, on_event=output)
        started = time.perf_counter()
        for i in range(0, len(samples), 1600):
            audio.put(samples[i:i + 1600])
            time.sleep(max(0, started + min(i + 1600, len(samples)) / 16000 - time.perf_counter()))
        audio.put(sentinel)
        worker.join(18)
        if not finished.is_set():
            cancel.set()
            raise AsrUnavailable("等待最终转写失败")
        return 0
    except AsrUnavailable as exc:
        print(f"无法转写：{exc}", file=sys.stderr)
        return 2
    except Exception as exc:
        print(f"无法转写：{type(exc).__name__}: {exc}", file=sys.stderr)
        return 2


def _run_benchmark(args) -> int:
    from .asr import StreamingAsr, read_wav_16k
    paths = _paths(args.models_dir)
    from .bundled_models import prepare_bundled
    prepare_bundled(paths.models_dir)
    asr = StreamingAsr(paths.models_dir, num_threads=2)
    started = time.perf_counter()
    asr.load()
    load_seconds = time.perf_counter() - started
    asr.warmup()
    samples = read_wav_16k(args.benchmark)
    duration = len(samples) / 16000.0
    # Offline throughput.
    t0 = time.perf_counter()
    final_text = asr.transcribe_samples(samples, feed_blocks=False)
    process_seconds = time.perf_counter() - t0
    # Real-time fed partial timeline.
    if args.realtime:
        stream = asr.recognizer.create_stream()
        import numpy as np
        t0 = time.perf_counter()
        last = ""
        first_partial = None
        update_times = []
        for i in range(0, len(samples), 1600):
            stream.accept_waveform(16000, samples[i:i + 1600])
            while asr.recognizer.is_ready(stream):
                asr.recognizer.decode_stream(stream)
            text = asr.recognizer.get_result(stream).strip()
            if text != last:
                now = time.perf_counter()
                last = text
                if text:
                    if first_partial is None:
                        first_partial = now - t0
                    update_times.append(round(now - t0, 3))
            # Feed in real time without blocking input.
            target = (i + 1600) / 16000.0
            delay = target - (time.perf_counter() - t0)
            if delay > 0:
                time.sleep(delay)
        before_flush = time.perf_counter()
        stream.accept_waveform(16000, np.zeros(3840, dtype=np.float32))
        stream.input_finished()
        while asr.recognizer.is_ready(stream):
            asr.recognizer.decode_stream(stream)
        final_text = asr.recognizer.get_result(stream).strip()
        final_latency = time.perf_counter() - before_flush
    else:
        first_partial = None
        update_times = []
        final_latency = None
    result = {
        "wav": str(args.benchmark),
        "duration_s": round(duration, 2),
        "load_s": round(load_seconds, 2),
        "processing_s": round(process_seconds, 3),
        "rtf": round(process_seconds / max(duration, 0.001), 4),
        "realtime": bool(args.realtime),
        "first_partial_s": round(first_partial, 3) if first_partial is not None else None,
        "partial_update_times_s": update_times,
        "final_after_last_audio_s": round(final_latency, 3) if final_latency is not None else None,
        "text": final_text,
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def main(argv: list[str] | None = None) -> int:
    _utf8_stdout()
    argv = list(sys.argv[1:] if argv is None else argv)
    parser = build_parser()
    args = parser.parse_args(argv)
    from .paths import AppPaths
    if args.asr_mode and args.transcribe is None:
        parser.error("--asr-mode 需要配合 --transcribe")
    if args.realtime and args.transcribe is None and args.benchmark is None:
        parser.error("--realtime 需要配合 --transcribe 或 --benchmark")
    if args.background and any(value is not None for value in (args.transcribe, args.benchmark)):
        parser.error("--background 仅用于启动桌面应用，不能与 --transcribe/--benchmark 同用")
    if args.background and (args.diagnose or args.list_devices):
        parser.error("--background 仅用于启动桌面应用")
    if args.list_devices:
        from .audio import list_input_devices
        devices = list_input_devices()
        if not devices:
            print("没有检测到输入设备。")
            return 1
        for device in devices:
            print(f"[{device.index}] {device.label()}  channels={device.channels}")
        return 0
    if args.diagnose:
        from .diagnostics import collect, format_text
        print(format_text(collect(_paths(args.models_dir))))
        return 0
    if args.transcribe is not None:
        return _run_transcribe(args)
    if args.benchmark is not None:
        return _run_benchmark(args)
    from .app import run_gui
    return run_gui(start_hidden=bool(args.background), update_token=args.update_token)


if __name__ == "__main__":
    raise SystemExit(main())
