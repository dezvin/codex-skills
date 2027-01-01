#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Local FFmpeg tools, source time maps and resumable video review."""

from __future__ import annotations

import argparse
import errno
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import Any, Optional

DEFAULT_AUDIO_BITRATE = "48k"
DEFAULT_AUDIO_SAMPLE_RATE = "24000"
DEFAULT_AUDIO_SPEED = 1.0
DEFAULT_AUDIO_CHUNK_MINUTES = 20.0
MAX_AUDIO_CHUNK_SECONDS = 4 * 3600  # ~86 MB at 48 kbps (< 100 MB tool limit)

PUBLISH_MAX_WIDTH = 1280
PUBLISH_MAX_HEIGHT = 720
PUBLISH_FPS = 30
PUBLISH_VIDEO_BITRATE_KBPS = 1100
PUBLISH_VIDEO_MAXRATE_KBPS = 1800
PUBLISH_AUDIO_BITRATE = "128k"


class ToolError(RuntimeError):
    """Structured error with machine-readable kind and optional details."""

    def __init__(self, kind: str, message: str, **details: Any) -> None:
        super().__init__(message)
        self.kind = kind
        self.details = {k: v for k, v in details.items() if v is not None}


@dataclass(frozen=True)
class Toolchain:
    ffmpeg: str
    ffprobe: str


@dataclass(frozen=True)
class MediaInfo:
    path: Path
    size_bytes: int
    duration: Optional[float]
    has_video: bool
    has_audio: bool
    width: int
    height: int
    fps: Optional[float]
    video_codec: Optional[str]
    audio_codec: Optional[str]
    audio_duration: Optional[float]
    video_duration: Optional[float]
    streams: list[dict[str, Any]]
    origin: float


def creation_flags() -> int:
    if sys.platform == "win32":
        return getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return 0


def resolve_toolchain() -> Toolchain:
    ffmpeg = shutil.which("ffmpeg")
    ffprobe = shutil.which("ffprobe")
    if not ffmpeg or not ffprobe:
        missing = [name for name, found in (("ffmpeg", ffmpeg), ("ffprobe", ffprobe)) if not found]
        raise ToolError(
            "missing_tool",
            f"Missing required FFmpeg binaries on PATH: {', '.join(missing)}.",
            missing=missing,
            install_hint="Install FFmpeg and ensure both ffmpeg and ffprobe are on PATH.",
        )
    return Toolchain(ffmpeg=ffmpeg, ffprobe=ffprobe)


def resolve_timeout(args: argparse.Namespace, default_sec: Optional[int]) -> Optional[int]:
    raw = getattr(args, "timeout", 0)
    val = int(raw) if raw is not None else 0
    if val < 0:
        raise ToolError("invalid_args", "--timeout must be >= 0")
    return val if val > 0 else default_sec


def run_cmd(cmd: list[str], timeout: Optional[int] = None) -> tuple[int, str, str]:
    try:
        completed = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            creationflags=creation_flags(),
        )
        return completed.returncode, completed.stdout or "", completed.stderr or ""
    except subprocess.TimeoutExpired as exc:
        raise ToolError(
            "timeout",
            f"Command timed out after {timeout}s: {Path(cmd[0]).name}",
            timeout_sec=timeout,
            command=Path(cmd[0]).name,
        ) from exc


def parse_timestamp(value: str | float | int) -> float:
    if isinstance(value, (int, float)):
        sec = float(value)
        if not math.isfinite(sec) or sec < 0:
            raise ValueError(f"Invalid timestamp: {value}")
        return sec
    text = str(value).strip()
    if not text:
        raise ValueError("Empty timestamp")
    if re.fullmatch(r"\d+(\.\d+)?", text):
        return float(text)
    parts = text.split(":")
    if (
        len(parts) in (2, 3)
        and all(re.fullmatch(r"\d+", x) for x in parts[:-1])
        and re.fullmatch(r"\d+(\.\d+)?", parts[-1])
    ):
        if float(parts[-1]) < 60 and (len(parts) == 2 or int(parts[-2]) < 60):
            return sum(float(n) * 60**i for i, n in enumerate(reversed(parts)))

    raise ValueError(f"Unsupported timestamp format: {value!r} (use seconds, MM:SS, or HH:MM:SS)")


def format_hms(seconds: Optional[float], force_hours: bool = False) -> str:
    if seconds is None or not math.isfinite(seconds) or seconds < 0:
        return "00:00"
    total, frac = divmod(ms(seconds), 1000)
    tail = f".{frac:03d}" if frac else ""
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    if h > 0 or force_hours:
        return f"{h:02d}:{m:02d}:{s:02d}{tail}"
    return f"{m:02d}:{s:02d}{tail}"


def finite_float(value: Any) -> Optional[float]:
    try:
        num = float(value)
        return num if math.isfinite(num) else None
    except (TypeError, ValueError):
        return None


def parse_fps(stream: Optional[dict[str, Any]]) -> Optional[float]:
    if not stream:
        return None
    for key in ("avg_frame_rate", "r_frame_rate"):
        raw = stream.get(key)
        if not raw or raw == "0/0":
            continue
        if "/" in str(raw):
            num_s, den_s = str(raw).split("/", 1)
            num, den = finite_float(num_s), finite_float(den_s)
            if num and den and den > 0:
                val = num / den
                if 0 < val < 1000:
                    return round(val, 2)
        else:
            val = finite_float(raw)
            if val and 0 < val < 1000:
                return round(val, 2)
    return None


def stream_duration(stream: Optional[dict[str, Any]]) -> Optional[float]:
    if not stream:
        return None
    dur = finite_float(stream.get("duration"))
    if dur is not None and dur > 0:
        return dur
    tags = stream.get("tags") or {}
    for k, v in tags.items():
        if str(k).upper().startswith("DURATION"):
            try:
                return parse_timestamp(str(v))
            except ValueError:
                pass
    return None


def probe_media(tc: Toolchain, path: Path, timeout: Optional[int] = 30) -> MediaInfo:
    if not path.is_file():
        raise ToolError("file_not_found", f"Input file not found: {path}", path=str(path))
    code, out, err = run_cmd(
        [
            tc.ffprobe,
            "-v",
            "error",
            "-show_entries",
            "format=duration,size,start_time:stream=index,codec_type,codec_name,width,height,r_frame_rate,avg_frame_rate,duration,start_time,channels,channel_layout,sample_rate:stream_disposition=attached_pic,default:stream_tags=title,language,duration,rotate:stream_side_data=rotation",
            "-of",
            "json",
            str(path),
        ],
        timeout=timeout or 30,
    )
    if code != 0:
        raise ToolError("ffmpeg_error", f"ffprobe failed for {path}: {err.strip()}", tool="ffprobe")
    data = json.loads(out)
    fmt = data.get("format") or {}
    streams = data.get("streams") or []

    video_stream = next(
        (
            s
            for s in streams
            if s.get("codec_type") == "video"
            and not (s.get("disposition") or {}).get("attached_pic")
        ),
        None,
    )
    audio_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)

    v_dur = stream_duration(video_stream)
    a_dur = stream_duration(audio_stream)
    f_dur = finite_float(fmt.get("duration"))
    duration = (
        f_dur
        if (f_dur is not None and f_dur > 0)
        else max([d for d in (v_dur, a_dur) if d is not None], default=None)
    )

    return MediaInfo(
        path=path,
        size_bytes=path.stat().st_size,
        duration=duration,
        has_video=video_stream is not None,
        has_audio=audio_stream is not None,
        width=int(video_stream.get("width") or 0) if video_stream else 0,
        height=int(video_stream.get("height") or 0) if video_stream else 0,
        fps=parse_fps(video_stream),
        video_codec=video_stream.get("codec_name") if video_stream else None,
        audio_codec=audio_stream.get("codec_name") if audio_stream else None,
        audio_duration=a_dur,
        video_duration=v_dur,
        origin=finite_float(fmt.get("start_time")) or 0.0,
        streams=streams,
    )


def capture_snapshot(path: Path) -> tuple[int, int]:
    st = path.stat()
    return st.st_size, st.st_mtime_ns


def ensure_input_unchanged(path: Path, snapshot: tuple[int, int]) -> None:
    if capture_snapshot(path) != snapshot:
        raise ToolError(
            "input_changed",
            "Input file changed during processing. Wait until recording or copying finishes.",
            path=str(path),
        )


def build_atempo_chain(speed: float) -> str:
    if speed <= 0:
        raise ValueError("Speed must be positive")
    if math.isclose(speed, 1.0, rel_tol=1e-4):
        return ""
    filters: list[str] = []
    remaining = speed
    while remaining > 2.0:
        filters.append("atempo=2.0")
        remaining /= 2.0
    while remaining < 0.5:
        filters.append("atempo=0.5")
        remaining /= 0.5
    filters.append(f"atempo={remaining:.4f}".rstrip("0").rstrip("."))
    return ",".join(filters)


def make_temp_sibling(target: Path) -> Path:
    token = uuid.uuid4().hex[:8]
    return target.with_name(f".{target.stem}.{token}.tmp{target.suffix}")


def ms(seconds):
    return int(round(seconds * 1000))


def stamp(value):
    return format_hms(value / 1000, True)


def pick_even(items, n):
    if n <= 0:
        return []
    if len(items) <= n:
        return items
    if n == 1:
        return [items[len(items) // 2]]
    return [items[round(i * (len(items) - 1) / (n - 1))] for i in range(n)]


def check_dest(target, source):
    if (
        target.is_symlink()
        or target.resolve() == source.resolve()
        or (target.exists() and target.samefile(source))
    ):
        raise ToolError("path_conflict", "Output overlaps input or is a link", path=str(target))


def safe_commit(temp_path, final_path, no_overwrite=True, *, exact=False):
    """Atomic no-clobber, even if a different process wins the race."""
    final_path.parent.mkdir(parents=True, exist_ok=True)
    for n in range(1, 10000):
        dest = (
            final_path
            if n == 1
            else final_path.with_name(f"{final_path.stem}_{n}{final_path.suffix}")
        )
        try:
            if os.name == "nt":
                temp_path.rename(dest)  # on Windows rename never replaces
            else:
                os.link(temp_path, dest)
                temp_path.unlink()
            return dest
        except FileExistsError:
            if exact:
                break
    raise ToolError("path_conflict", "Destination occupied", path=str(final_path))


def write_new(path, text):
    path = path.absolute()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = make_temp_sibling(path)
    try:
        tmp.write_text(text, encoding="utf-8")
        return safe_commit(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def validate_sync(info, expected):
    if expected and abs((info.duration or 0) - expected) > max(0.35, 2 / (info.fps or 25)):
        raise ToolError(
            "encoder_error", "Duration mismatch", expected=expected, actual=info.duration
        )
    if info.has_audio and info.has_video:
        durations = [info.video_duration, info.audio_duration]
        starts = [
            finite_float(st.get("start_time"))
            for st in info.streams
            if st["codec_type"] in ("audio", "video")
        ]
        if (all(durations) and abs(durations[0] - durations[1]) > 0.35) or (
            len(starts) == 2 and None not in starts and abs(starts[0] - starts[1]) > 0.2
        ):
            raise ToolError(
                "encoder_error",
                "Audio/video stream timing differs; inspect original tracks",
                starts=starts,
                durations=durations,
            )


def select_track(info, index):
    tracks = [s for s in info.streams if s.get("codec_type") == "audio"]
    if index < 0 or index >= len(tracks):
        raise ToolError("invalid_args", "No such audio track", available=len(tracks))
    return tracks[index]


def ratio(speed):
    if not math.isfinite(speed) or not 0.1 <= speed <= 10:
        raise ValueError("Speed must be within 0.1..10")
    return Fraction(str(speed)).limit_denominator(100000)


def interval(info, args):
    start = ms(parse_timestamp(args.start))
    if args.end is None and not info.duration:
        raise ValueError("Unknown duration: provide --end")
    end = ms(parse_timestamp(args.end)) if args.end is not None else ms(info.duration)
    if start >= end or (info.duration and end > ms(info.duration)):
        raise ValueError("Expected 0 <= start < end <= source duration")
    return start, end


def silence_ranges(tc, src, track, start, end, timeout):
    rc, _, log = run_cmd(
        [
            tc.ffmpeg,
            "-nostdin",
            "-hide_banner",
            "-ss",
            str(start / 1000),
            "-t",
            str((end - start) / 1000),
            "-i",
            str(src),
            "-map",
            f"0:a:{track}",
            "-af",
            "aresample=async=1:first_pts=0,silencedetect=n=-45dB:d=0.35",
            "-f",
            "null",
            "-",
        ],
        timeout,
    )
    if rc:
        raise ToolError("ffmpeg_error", "Cannot locate pauses", log=log[-500:])
    starts = re.findall(r"silence_start:\s*([0-9.e+-]+)", log)
    ends = re.findall(r"silence_end:\s*([0-9.e+-]+)", log)
    return [(start + ms(float(a)), min(end, start + ms(float(b)))) for a, b in zip(starts, ends)]


def validate_media_output(
    tc: Toolchain,
    out_path: Path,
    require_video: bool,
    require_audio: bool,
    expected_duration: Optional[float],
) -> MediaInfo:
    if not out_path.is_file() or out_path.stat().st_size == 0:
        raise ToolError(
            "ffmpeg_error", f"Output file is missing or empty: {out_path}", path=str(out_path)
        )
    info = probe_media(tc, out_path)
    if require_video and not info.has_video:
        raise ToolError(
            "ffmpeg_error", f"Output video stream missing: {out_path}", path=str(out_path)
        )
    if require_audio and not info.has_audio:
        raise ToolError(
            "ffmpeg_error", f"Output audio stream missing: {out_path}", path=str(out_path)
        )
    if expected_duration is not None and info.duration is not None:
        tolerance = max(2.5, expected_duration * 0.03)
        if abs(info.duration - expected_duration) > tolerance:
            raise ToolError(
                "ffmpeg_error",
                f"Output duration mismatch: expected ~{expected_duration:.1f}s, got {info.duration:.1f}s",
                expected_sec=round(expected_duration, 2),
                actual_sec=round(info.duration, 2),
            )
    return info


def detect_video_encoder(tc: Toolchain) -> str:
    code, out, _ = run_cmd([tc.ffmpeg, "-hide_banner", "-encoders"], timeout=20)
    avail = out.lower() if code == 0 else ""
    candidates = ["h264_nvenc", "h264_amf", "h264_qsv", "libx264"]
    for enc in candidates:
        if enc not in avail:
            continue
        cmd = [
            tc.ffmpeg,
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=s=640x360:r=30:d=1",
            "-pix_fmt",
            "nv12" if enc == "h264_qsv" else "yuv420p",
            "-c:v",
            enc,
            "-frames:v",
            "15",
            "-f",
            "null",
            "-",
        ]
        rc, _, _ = run_cmd(cmd, timeout=20)
        if rc == 0:
            return enc
    raise ToolError("encoder_error", "No working H.264 encoder found in FFmpeg")


def publish_encoder_args(
    encoder: str, rate=PUBLISH_VIDEO_BITRATE_KBPS, peak=PUBLISH_VIDEO_MAXRATE_KBPS
) -> list[str]:
    if encoder == "h264_nvenc":
        return [
            "-c:v",
            "h264_nvenc",
            "-preset",
            "p4",
            "-rc",
            "vbr",
            "-b:v",
            f"{rate}k",
            "-maxrate",
            f"{peak}k",
            "-bufsize",
            f"{peak * 2}k",
        ]
    if encoder == "h264_amf":
        return [
            "-c:v",
            "h264_amf",
            "-quality",
            "balanced",
            "-rc",
            "vbr_peak",
            "-b:v",
            f"{rate}k",
            "-maxrate",
            f"{peak}k",
            "-bufsize",
            f"{peak * 2}k",
        ]
    if encoder == "h264_qsv":
        return [
            "-c:v",
            "h264_qsv",
            "-preset",
            "medium",
            "-b:v",
            f"{rate}k",
            "-maxrate",
            f"{peak}k",
        ]
    return [
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-b:v",
        f"{rate}k",
        "-maxrate",
        f"{peak}k",
        "-bufsize",
        f"{peak * 2}k",
    ]


def find_system_font() -> Optional[Path]:
    candidates = [
        Path("C:/Windows/Fonts/arialbd.ttf"),
        Path("C:/Windows/Fonts/arial.ttf"),
        Path("C:/Windows/Fonts/segoeui.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
        Path("/System/Library/Fonts/Supplemental/Arial Bold.ttf"),
        Path("/System/Library/Fonts/Helvetica.ttc"),
    ]
    for path in candidates:
        if path.is_file():
            return path
    return None


def escape_drawtext_path(path: Path) -> str:
    # FFmpeg filtergraph escaping for Windows drive letters and backslashes.
    s = path.as_posix()
    return s.replace("\\", "/").replace(":", r"\:").replace("'", r"\'")


def escape_drawtext_text(text: str) -> str:
    return text.replace("\\", r"\\").replace(":", r"\:").replace("'", r"\'")


def cmd_probe(tc: Toolchain, args: argparse.Namespace) -> dict[str, Any]:
    timeout_sec = resolve_timeout(args, 30)
    info = probe_media(tc, Path(args.input).resolve(), timeout=timeout_sec)
    return {
        "ok": True,
        "path": str(info.path),
        "size_mb": round(info.size_bytes / (1024 * 1024), 2),
        "duration_sec": round(info.duration, 2) if info.duration is not None else None,
        "duration_hms": format_hms(info.duration),
        "has_video": info.has_video,
        "has_audio": info.has_audio,
        "width": info.width,
        "height": info.height,
        "fps": info.fps,
        "video_codec": info.video_codec,
        "audio_codec": info.audio_codec,
        "duration_ms": ms(info.duration) if info.duration else None,
        "size_bytes": info.size_bytes,
        "origin_sec": info.origin,
        "streams": info.streams,
        "temp_free_bytes": shutil.disk_usage(tempfile.gettempdir()).free,
    }


def cmd_media(tc, args):
    """Produce bounded, independently decodable parts, never seek inside a derivative."""
    video = args.command == "clip"
    src = Path(args.input).resolve()
    snapshot = capture_snapshot(src)
    info = probe_media(tc, src)
    start, end = interval(info, args)
    speed = ratio(args.speed)
    use_audio = not video or (info.has_audio and not args.mute)
    if video and not info.has_video:
        raise ValueError("No video track")
    if use_audio:
        select_track(info, args.track)
    if not re.fullmatch(r"[1-9]\d*[kK]?", args.bitrate):
        raise ValueError("Use a bitrate such as 48k")
    abps = int(args.bitrate.lower().rstrip("k")) * (
        1000 if args.bitrate.lower().endswith("k") else 1
    )
    if video and (not 0 < args.fps <= 120 or args.height < 120 or args.video_kbps < 50):
        raise ValueError("Invalid video profile")
    if args.chunk_minutes < 0 or args.overlap < 0 or args.max_bytes < 4096:
        raise ValueError("Invalid split parameters")
    bps = (args.video_kbps * 1000 if video else 0) + (abps if use_audio else 0)
    wall_limit = min(
        MAX_AUDIO_CHUNK_SECONDS,
        args.chunk_minutes * 60 or MAX_AUDIO_CHUNK_SECONDS,
        args.max_bytes * 8 * 0.94 / bps,
    )
    cap = int(wall_limit * 1000 * speed)
    if cap < 100:
        raise ValueError("Byte limit too small")
    shared = min(ms(args.overlap), cap // 4)
    left = shared // 2
    right = shared - left
    out_dir = (
        Path(args.output_dir).resolve()
        if args.output_dir
        else Path(tempfile.mkdtemp(prefix="avr_"))
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    timeout = resolve_timeout(args, 600)
    enc = ("libx264" if args.cpu else detect_video_encoder(tc)) if video else None
    ext = ".mp4" if video else "." + args.format
    stem = re.sub(r'[<>:"/\\|?*]+', "_", src.stem).strip()[:65] or "recording"
    af = ["aresample=async=1:first_pts=0"]
    if speed != 1:
        af.append(build_atempo_chain(float(speed)))
    if not video and not args.natural and not args.no_loudnorm:
        af.append("loudnorm=I=-16:TP=-1.5:LRA=11")
    results = []
    warnings = []
    if (
        info.has_audio
        and len([t for t in info.streams if t["codec_type"] == "audio"]) > 1
        and use_audio
    ):
        warnings.append(f"Using audio track {args.track} only")
    if video:
        width = 2 * round(args.height * 8 / 9)
        vf = (
            f"setpts=PTS*{speed.denominator}/{speed.numerator},fps={args.fps},"
            f"scale=w=min({width}\\,iw):h=min({args.height}\\,ih):force_original_aspect_ratio=decrease:force_divisible_by=2"
        )

    def render(core_a, core_b, depth=0):
        nonlocal enc
        a = max(start, core_a - left)
        b = min(end, core_b + right)
        length = float((b - a) / speed) / 1000
        if shutil.disk_usage(out_dir).free < min(args.max_bytes, length * bps / 8) + 4096:
            raise ToolError("disk_full", "Insufficient space for next part", source_start_ms=a)
        target = out_dir / f"{stem}_{args.command}_{a}-{b}{ext}"
        check_dest(target, src)
        tmp = make_temp_sibling(target)
        try:
            while True:
                cmd = [
                    tc.ffmpeg,
                    "-nostdin",
                    "-y",
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-xerror",
                    "-ss",
                    str(a / 1000),
                    "-t",
                    str((b - a) / 1000),
                    "-i",
                    str(src),
                ]
                if video:
                    pix = "nv12" if enc == "h264_qsv" else "yuv420p"
                    cmd += ["-map", "0:V:0", "-vf", vf + ",format=" + pix]
                    cmd += publish_encoder_args(enc, args.video_kbps, round(args.video_kbps * 1.5))
                if use_audio:
                    filters = (
                        af + [f"apad=whole_dur={length}", f"atrim=duration={length}"]
                        if video
                        else af
                    )
                    cmd += ["-map", f"0:a:{args.track}", "-af", ",".join(filters)]
                    if not args.natural:
                        cmd += ["-ac", "1", "-ar", DEFAULT_AUDIO_SAMPLE_RATE]
                    cmd += ["-c:a", "libmp3lame" if ext == ".mp3" else "aac", "-b:a", args.bitrate]
                if ext != ".mp3":
                    cmd += ["-movflags", "+faststart"]
                rc, _, err = run_cmd(cmd + [str(tmp)], timeout)
                if rc == 0:
                    break
                if "No space left" in err:
                    raise ToolError("disk_full", "Output disk full")
                if not video or enc == "libx264":
                    raise ToolError(
                        "ffmpeg_error", "Cannot encode part", source_start_ms=a, log=err[-900:]
                    )
                warnings.append(f"{enc} failed. Using CPU")
                enc = "libx264"
            ensure_input_unchanged(src, snapshot)
            out = validate_media_output(tc, tmp, video, use_audio, length)
            validate_sync(out, length)
            if out.size_bytes > args.max_bytes:
                tmp.unlink()
                span = core_b - core_a
                if depth >= 8 or span < max(500, shared):
                    raise ToolError(
                        "size_limit",
                        "Reduce overlap or bitrate",
                        actual=out.size_bytes,
                        limit=args.max_bytes,
                    )
                portion = min(0.75, max(0.25, args.max_bytes / out.size_bytes * 0.90))
                mid = core_a + int(span * portion)
                warnings.append(f"Resplit {a}-{b} ms after size check")
                render(core_a, mid, depth + 1)
                render(mid, core_b, depth + 1)
                return
            path = safe_commit(tmp, target)
            results.append(
                dict(
                    path=str(path),
                    size_bytes=out.size_bytes,
                    size_mb=round(out.size_bytes / 1048576, 3),
                    duration_ms=ms(out.duration),
                    duration_sec=out.duration,
                    duration_hms=format_hms(out.duration),
                    source_start_ms=a,
                    source_end_ms=b,
                    source_start_sec=a / 1000,
                    source_end_sec=b / 1000,
                    source_start_hms=stamp(a),
                    source_end_hms=stamp(b),
                    core_ms=[core_a, core_b],
                    speed=[speed.numerator, speed.denominator],
                    track=args.track if use_audio else None,
                    fps=out.fps,
                    width=out.width,
                    height=out.height,
                    encoder=enc,
                    fingerprint=fingerprint(path),
                )
            )
            if getattr(args, "job", None):
                record_part(args, results[-1])
        finally:
            tmp.unlink(missing_ok=True)

    pos = start
    while pos < end:
        remaining = end - pos
        if remaining + (left if pos != start else 0) <= cap:
            cut = end
        else:
            cut = pos + cap - shared
            # Reserve enough material for a decodable tail.
            cut = min(cut, end - min(1000, cap // 4))
            if use_audio and not args.no_pauses and cut - pos >= 2000:
                lo = max(pos + (cut - pos) // 2, cut - 8000)
                pauses = silence_ranges(tc, src, args.track, lo, cut, timeout)
                if pauses:
                    a, b = pauses[-1]
                    cut = max(lo, min(cut, b - 150, (a + b) // 2 if b - a < 1000 else b - 200))
        render(pos, cut)
        pos = cut
    return dict(
        ok=True,
        input=str(src),
        speed=args.speed,
        chunk_minutes=args.chunk_minutes,
        output_dir=str(out_dir),
        warnings=warnings,
        files=results,
    )


def extract_tile_frame(
    tc: Toolchain,
    src: Path,
    sec: float,
    tile_width: int,
    label: str,
    font: Optional[Path],
    dest: Path,
    timeout: int = 30,
) -> bool:
    scale_f = f"scale={tile_width}:-2:flags=lanczos"
    if font is not None:
        font_esc = escape_drawtext_path(font)
        text_esc = escape_drawtext_text(label)
        draw_f = (
            f"drawtext=fontfile='{font_esc}':text='{text_esc}':"
            "x=8:y=8:fontsize=20:fontcolor=white:box=1:boxcolor=black@0.72:boxborderw=5"
        )
        cmd = [
            tc.ffmpeg,
            "-y",
            "-nostdin",
            "-hide_banner",
            "-loglevel",
            "error",
            "-ss",
            f"{sec:.3f}",
            "-i",
            str(src),
            "-map",
            "0:V:0",
            "-frames:v",
            "1",
            "-vf",
            f"{scale_f},{draw_f}",
            "-q:v",
            "3",
            str(dest),
        ]
        rc, _, _ = run_cmd(cmd, timeout=timeout)
        if rc == 0 and dest.is_file() and dest.stat().st_size > 0:
            return True

    # Fallback without drawtext if font or libfreetype is unavailable.
    cmd = [
        tc.ffmpeg,
        "-y",
        "-nostdin",
        "-hide_banner",
        "-loglevel",
        "error",
        "-ss",
        f"{sec:.3f}",
        "-i",
        str(src),
        "-map",
        "0:V:0",
        "-frames:v",
        "1",
        "-vf",
        scale_f,
        "-q:v",
        "3",
        str(dest),
    ]
    rc, _, err = run_cmd(cmd, timeout=timeout)
    if rc != 0 or not dest.is_file() or dest.stat().st_size == 0:
        raise ToolError("ffmpeg_error", f"Failed to extract frame at {sec:.2f}s: {err.strip()}")
    return False


def assemble_contact_sheet(
    tc: Toolchain,
    src: Path,
    timestamps: list[float],
    cols: int,
    rows: int,
    tile_width: int,
    final_path: Path,
    force_hours: bool,
    timeout_sec: int,
) -> tuple[Path, float, bool, list[dict[str, Any]]]:
    font = find_system_font()
    work_dir = Path(tempfile.mkdtemp(prefix="avr_tiles_"))
    temp_out = make_temp_sibling(final_path)
    cells: list[dict[str, Any]] = []
    burned_all = True
    tile_timeout = max(15, min(timeout_sec, 60))

    try:
        for idx, sec in enumerate(timestamps):
            label = format_hms(sec, force_hours=force_hours)
            tile_file = work_dir / f"tile_{idx + 1:03d}.jpg"
            burned = extract_tile_frame(
                tc, src, sec, tile_width, label, font, tile_file, timeout=tile_timeout
            )
            burned_all = burned_all and burned
            cells.append(
                {
                    "index": idx + 1,
                    "row": idx // cols + 1,
                    "col": idx % cols + 1,
                    "sec": round(sec, 3),
                    "hms": label,
                }
            )

        pattern = str(work_dir / "tile_%03d.jpg")
        cmd = [
            tc.ffmpeg,
            "-y",
            "-nostdin",
            "-hide_banner",
            "-loglevel",
            "error",
            "-framerate",
            "1",
            "-i",
            pattern,
            "-vf",
            f"tile={cols}x{rows}:padding=4:margin=4:color=black",
            "-frames:v",
            "1",
            "-q:v",
            "3",
            str(temp_out),
        ]
        rc, _, err = run_cmd(cmd, timeout=timeout_sec)
        if rc != 0 or not temp_out.is_file() or temp_out.stat().st_size == 0:
            raise ToolError("ffmpeg_error", f"FFmpeg tile assembly failed: {err.strip()}")

        committed = safe_commit(temp_out, final_path, no_overwrite=False)
        size_kb = round(committed.stat().st_size / 1024, 1)
        return committed, size_kb, burned_all, cells
    except BaseException:
        if temp_out.exists():
            temp_out.unlink(missing_ok=True)
        raise
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)


def cmd_grid(tc: Toolchain, args: argparse.Namespace) -> dict[str, Any]:
    timeout_sec = resolve_timeout(args, 60) or 60
    src = Path(args.input).resolve()
    info = probe_media(tc, src, timeout=min(timeout_sec, 30))
    if not info.has_video:
        raise ToolError("ffmpeg_error", f"No video stream found in {src}", path=str(src))

    start_s = parse_timestamp(args.start)
    end_s = parse_timestamp(args.end)
    if info.duration is not None:
        if start_s >= info.duration:
            raise ToolError("invalid_args", "Start is outside the recording")
        end_s = min(end_s, max(start_s, info.duration - 1 / (info.fps or 10)))
    if end_s < start_s:
        raise ToolError("invalid_args", "--end must be >= --start")

    cols = max(1, int(args.cols))
    rows = max(1, int(args.rows))
    count = cols * rows
    tile_width = max(160, int(args.tile_width))

    if count == 1 or math.isclose(start_s, end_s):
        timestamps = [start_s] * count
    else:
        step = (end_s - start_s) / (count - 1)
        timestamps = [start_s + i * step for i in range(count)]

    force_hours = end_s >= 3600
    if args.output:
        final_path = Path(args.output).resolve()
        final_path.parent.mkdir(parents=True, exist_ok=True)
    else:
        tmp_dir = Path(tempfile.mkdtemp(prefix="avr_grid_"))
        final_path = tmp_dir / f"grid_{int(start_s)}s_{int(end_s)}s_{cols}x{rows}.jpg"

    committed, size_kb, burned_all, cells = assemble_contact_sheet(
        tc, src, timestamps, cols, rows, tile_width, final_path, force_hours, timeout_sec
    )
    return {
        "ok": True,
        "input": str(src),
        "output": str(committed),
        "size_kb": size_kb,
        "cols": cols,
        "rows": rows,
        "start_sec": round(start_s, 2),
        "end_sec": round(end_s, 2),
        "timecodes_burned": burned_all,
        "cells": cells,
    }


def _interval_scene_points(
    start_s: float, end_s: float, span: float, max_frames: int
) -> list[tuple[float, Optional[float]]]:
    if span <= 0.1 or math.isclose(start_s, end_s):
        return [(start_s, None)]
    if span <= 60.0:
        count = max(2, int(span // 2) + 1)
    else:
        count = min(max_frames, max(4, int(span // 5) + 1))
    step = (end_s - start_s) / (count - 1)
    return [(start_s + i * step, None) for i in range(count)]


def cmd_scenes(tc: Toolchain, args: argparse.Namespace) -> dict[str, Any]:
    timeout_sec = resolve_timeout(args, 300) or 300
    src = Path(args.input).resolve()
    info = probe_media(tc, src, timeout=min(timeout_sec, 30))
    if not info.has_video:
        raise ToolError("ffmpeg_error", f"No video stream found in {src}", path=str(src))

    threshold = float(args.threshold)
    min_gap = float(args.min_gap)
    max_frames = int(args.max_frames)
    cols = int(args.cols)
    tile_width = int(args.tile_width)
    if threshold <= 0 or min_gap < 0 or max_frames < 1 or cols < 1 or tile_width < 160:
        raise ToolError("invalid_args", "Invalid scenes parameter value")

    start_s = parse_timestamp(args.start)
    if args.end is None and not info.duration:
        raise ValueError("Provide --end for unknown duration")
    end_s = (
        parse_timestamp(args.end)
        if args.end is not None
        else (info.duration if info.duration is not None else start_s)
    )
    if info.duration is not None:
        if start_s >= info.duration:
            raise ToolError("invalid_args", "Start is outside the recording")
        end_s = min(end_s, max(start_s, info.duration - 1 / (info.fps or 10)))
    if end_s < start_s:
        raise ToolError("invalid_args", "--end must be >= --start")

    span = max(0.0, end_s - start_s)
    if not span and args.strategy == "scdet":
        raise ValueError("scdet needs a nonempty interval")
    strategy_requested = args.strategy
    strategy_used = (
        ("interval" if span <= 60.0 else "scdet")
        if strategy_requested == "auto"
        else strategy_requested
    )
    fallback_reason: Optional[str] = None
    detected_count = 0

    if strategy_used == "scdet":
        cmd = [tc.ffmpeg, "-hide_banner", "-nostdin", "-loglevel", "info"]
        if start_s > 0:
            cmd.extend(["-ss", f"{start_s:.3f}"])
        if span > 0:
            cmd.extend(["-t", f"{span:.3f}"])
        cmd.extend(
            [
                "-i",
                str(src),
                "-map",
                "0:V:0",
                "-vf",
                f"fps=2,scdet=t={threshold}:s=0",
                "-f",
                "null",
                "-",
            ]
        )
        rc, _, err = run_cmd(cmd, timeout=timeout_sec)
        if rc != 0:
            raise ToolError("ffmpeg_error", f"FFmpeg scdet failed: {err.strip()}")

        raw_cuts: list[tuple[float, float]] = []
        for match in re.finditer(
            r"lavfi\.scd\.score:\s*([0-9.]+),\s*lavfi\.scd\.time:\s*([0-9.]+)", err
        ):
            score = round(float(match.group(1)), 2)
            scd_time = float(match.group(2))
            src_sec = start_s + scd_time
            if src_sec <= end_s + 0.1:
                raw_cuts.append((min(src_sec, end_s), score))
        raw_cuts.sort(key=lambda item: item[0])

        deduped: list[tuple[float, Optional[float]]] = []
        for sec, score in raw_cuts:
            if not deduped or (sec - deduped[-1][0]) >= min_gap:
                deduped.append((sec, score))

        detected_count = len(deduped)
        if detected_count == 0:
            strategy_used = "interval"
            fallback_reason = "scdet_zero_scenes"
            selected = _interval_scene_points(start_s, end_s, span, max_frames)
        else:
            selected = list(deduped)
            if selected[0][0] > start_s + min_gap:
                selected.insert(0, (start_s, None))
    else:
        selected = _interval_scene_points(start_s, end_s, span, max_frames)

    all_points = raw_cuts if strategy_used == "scdet" else selected
    candidates_path = None
    if args.candidates or len(all_points) > max_frames:
        location = (
            Path(args.candidates)
            if args.candidates
            else (
                Path(args.output).with_suffix(".candidates.json")
                if args.output
                else Path(tempfile.mkdtemp(prefix="avr_points_")) / "candidates.json"
            )
        )
        candidates_path = str(
            write_new(location, json.dumps([{"sec": t, "score": sc} for t, sc in all_points]))
        )
    if strategy_used == "scdet" and max_frames > 1:
        # Keep coverage anchors even when many cuts cluster in one scene.
        anchors = _interval_scene_points(start_s, end_s, span, max(2, max_frames // 3))
        anchors = [(start_s, None), (end_s, None)] if len(anchors) < 2 else anchors
        extra = [(t, sc) for t, sc in selected if all(abs(t - a) > 0.05 for a, _ in anchors)]
        room = max_frames - len(anchors)
        chosen = pick_even(extra, room)
        selected = sorted(anchors + chosen)
    subsampled = len(all_points) > max_frames or (
        strategy_used == "scdet" and max_frames > 1 and len(chosen) < len(extra)
    )
    if len(selected) > max_frames:
        subsampled = True
        if max_frames == 1:
            selected = [selected[0]]
        else:
            indices = [round(i * (len(selected) - 1) / (max_frames - 1)) for i in range(max_frames)]
            selected = [selected[idx] for idx in indices]

    force_hours = end_s >= 3600
    timestamps = [sec for sec, _ in selected]

    if args.no_sheet:
        scenes_list = [
            {
                "index": idx + 1,
                "row": idx // cols + 1,
                "col": idx % cols + 1,
                "sec": round(sec, 3),
                "hms": format_hms(sec, force_hours=force_hours),
                "score": score,
            }
            for idx, (sec, score) in enumerate(selected)
        ]
        return {
            "ok": True,
            "input": str(src),
            "strategy_requested": strategy_requested,
            "strategy_used": strategy_used,
            "fallback_reason": fallback_reason,
            "detected_count": detected_count,
            "selected_count": len(scenes_list),
            "subsampled": subsampled,
            "candidates": candidates_path,
            "candidate_count": len(all_points),
            "start_sec": round(start_s, 2),
            "end_sec": round(end_s, 2),
            "output": None,
            "size_kb": None,
            "cols": None,
            "rows": None,
            "timecodes_burned": False,
            "scenes": scenes_list,
        }

    rows = max(1, math.ceil(len(timestamps) / cols))
    if args.output:
        final_path = Path(args.output).resolve()
        final_path.parent.mkdir(parents=True, exist_ok=True)
    else:
        tmp_dir = Path(tempfile.mkdtemp(prefix="avr_scenes_"))
        final_path = tmp_dir / f"scenes_{int(start_s)}s_{int(end_s)}s_{cols}x{rows}.jpg"

    committed, size_kb, burned_all, cells = assemble_contact_sheet(
        tc,
        src,
        timestamps,
        cols,
        rows,
        tile_width,
        final_path,
        force_hours,
        min(timeout_sec, 120),
    )
    for cell, (_, score) in zip(cells, selected):
        cell["score"] = score

    return {
        "ok": True,
        "input": str(src),
        "strategy_requested": strategy_requested,
        "strategy_used": strategy_used,
        "fallback_reason": fallback_reason,
        "detected_count": detected_count,
        "selected_count": len(cells),
        "subsampled": subsampled,
        "candidates": candidates_path,
        "candidate_count": len(all_points),
        "start_sec": round(start_s, 2),
        "end_sec": round(end_s, 2),
        "output": str(committed),
        "size_kb": size_kb,
        "cols": cols,
        "rows": rows,
        "timecodes_burned": burned_all,
        "scenes": cells,
    }


def _extract_single_frame(
    tc: Toolchain,
    src: Path,
    at_s: float,
    width: int,
    final_path: Path,
    force_hours: bool,
    timeout_sec: int,
    crop=None,
) -> dict[str, Any]:
    temp_out = make_temp_sibling(final_path)
    cmd = [
        tc.ffmpeg,
        "-y",
        "-nostdin",
        "-hide_banner",
        "-loglevel",
        "error",
        "-ss",
        f"{at_s:.3f}",
        "-i",
        str(src),
        "-map",
        "0:V:0",
        "-frames:v",
        "1",
    ]
    filters = []
    if crop:
        filters.append("crop=" + crop + ":exact=1")
    if width > 0:
        filters.append(f"scale={width}:-2:flags=lanczos")
    cmd[cmd.index("-loglevel") + 1] = "info"
    cmd.extend(["-vf", ",".join(filters + ["showinfo"])])
    cmd.extend(["-q:v", "2", str(temp_out)])

    try:
        rc, _, err = run_cmd(cmd, timeout=timeout_sec)
        if rc != 0 or not temp_out.is_file() or temp_out.stat().st_size == 0:
            raise ToolError("ffmpeg_error", f"FFmpeg frame extraction failed: {err.strip()}")
        observed = re.search(r"showinfo.*?n:\s*0\s+pts:.*?pts_time:\s*([-+.0-9eE]+)", err)
        actual = round(at_s + float(observed[1]), 6) if observed else None
        out_info = probe_media(tc, temp_out, timeout=min(timeout_sec, 30))
        committed = safe_commit(temp_out, final_path, no_overwrite=False)
        return {
            "output": str(committed),
            "size_kb": round(committed.stat().st_size / 1024, 1),
            "at_sec": round(at_s, 6),
            "decoded_sec": actual,
            "at_hms": format_hms(at_s, force_hours=force_hours),
            "width": out_info.width,
            "height": out_info.height,
        }
    except BaseException:
        if temp_out.exists():
            temp_out.unlink(missing_ok=True)
        raise


def cmd_frame(tc: Toolchain, args: argparse.Namespace) -> dict[str, Any]:
    timeout_sec = resolve_timeout(args, 30) or 30
    src = Path(args.input).resolve()
    info = probe_media(tc, src, timeout=min(timeout_sec, 30))
    if not info.has_video:
        raise ToolError("ffmpeg_error", f"No video stream found in {src}", path=str(src))

    raw_ats = [item for group in args.at for item in group]
    if not raw_ats:
        raise ToolError("invalid_args", "At least one --at timestamp is required")
    if len(raw_ats) > 1 and args.output:
        raise ToolError(
            "invalid_args",
            "Use --output-dir instead of --output when extracting multiple frames.",
        )

    width = int(args.width)
    if width < 0:
        raise ToolError("invalid_args", "--width must be >= 0")

    if args.crop:
        if not re.fullmatch(r"\d+:\d+:\d+:\d+", args.crop):
            raise ValueError("Expected width:height:x:y in displayed pixels")
        w, h, x, y = map(int, args.crop.split(":"))
        if not w or not h:
            raise ValueError("Crop must be nonempty")
        vw, vh = info.width, info.height
        if any(
            abs(float(data.get("rotation", 0))) % 180 == 90
            for st in info.streams
            for data in st.get("side_data_list", [])
        ):
            vw, vh = vh, vw
        if w + x > vw or h + y > vh:
            raise ValueError("Crop outside the image")
    timestamps: list[float] = []
    for raw_at in raw_ats:
        at_s = parse_timestamp(raw_at)
        if info.duration is not None and at_s >= info.duration:
            raise ValueError("Frame time is outside the recording")
        timestamps.append(at_s)

    force_hours = bool((info.duration or 0.0) >= 3600 or max(timestamps) >= 3600)

    if len(timestamps) == 1:
        at_s = timestamps[0]
        if args.output:
            final_path = Path(args.output).resolve()
            final_path.parent.mkdir(parents=True, exist_ok=True)
        elif args.output_dir:
            out_dir = Path(args.output_dir).resolve()
            out_dir.mkdir(parents=True, exist_ok=True)
            final_path = out_dir / f"frame_{ms(at_s)}ms.jpg"
        else:
            tmp_dir = Path(tempfile.mkdtemp(prefix="avr_frame_"))
            final_path = tmp_dir / f"frame_{ms(at_s)}ms.jpg"

        meta = _extract_single_frame(
            tc, src, at_s, width, final_path, force_hours, timeout_sec, args.crop
        )
        return {"ok": True, "input": str(src), **meta}

    if args.output_dir:
        out_dir = Path(args.output_dir).resolve()
        out_dir.mkdir(parents=True, exist_ok=True)
    else:
        out_dir = Path(tempfile.mkdtemp(prefix="avr_frames_"))

    files: list[dict[str, Any]] = []
    for idx, at_s in enumerate(timestamps, start=1):
        final_path = out_dir / f"frame_{idx:02d}_{ms(at_s)}ms.jpg"
        meta = _extract_single_frame(
            tc, src, at_s, width, final_path, force_hours, timeout_sec, args.crop
        )
        files.append({"index": idx, **meta})

    return {
        "ok": True,
        "input": str(src),
        "output_dir": str(out_dir),
        "count": len(files),
        "files": files,
    }


def detect_edge_silence(
    tc: Toolchain,
    src: Path,
    duration: Optional[float],
    silence_db: float,
    silence_min: float,
    silence_pad: float,
    timeout: Optional[int],
    track: int = 0,
) -> dict[str, Any]:
    if duration is None or duration <= 0:
        return {"enabled": True, "trimmed": False, "reason": "unknown_duration"}

    cmd = [
        tc.ffmpeg,
        "-hide_banner",
        "-nostdin",
        "-loglevel",
        "info",
        "-i",
        str(src),
        "-map",
        f"0:a:{track}",
        "-vn",
        "-af",
        f"silencedetect=n={silence_db}dB:d={silence_min}",
        "-f",
        "null",
        "-",
    ]
    rc, _, err = run_cmd(cmd, timeout=timeout or 300)
    if rc != 0:
        raise ToolError("ffmpeg_error", f"FFmpeg silencedetect failed: {err.strip()}")

    intervals: list[tuple[float, Optional[float]]] = []
    for line in err.splitlines():
        m_start = re.search(r"silence_start:\s*([-0-9.]+)", line)
        if m_start:
            intervals.append((max(0.0, float(m_start.group(1))), None))
            continue
        m_end = re.search(r"silence_end:\s*([-0-9.]+)", line)
        if m_end and intervals and intervals[-1][1] is None:
            intervals[-1] = (intervals[-1][0], float(m_end.group(1)))

    trim_start = 0.0
    trim_end = duration

    if intervals and intervals[0][0] <= 0.15 and intervals[0][1] is not None:
        cand_start = max(0.0, intervals[0][1] - silence_pad)
        if cand_start >= 0.25:
            trim_start = cand_start

    if intervals and (intervals[-1][1] is None or abs(intervals[-1][1] - duration) <= 0.35):
        cand_end = min(duration, intervals[-1][0] + silence_pad)
        if (duration - cand_end) >= 0.25:
            trim_end = cand_end

    if trim_start == 0.0 and trim_end == duration:
        return {"enabled": True, "trimmed": False, "reason": "no_edge_silence"}

    if (trim_end - trim_start) < 1.0:
        return {"enabled": True, "trimmed": False, "reason": "mostly_silent_skipped"}

    return {
        "enabled": True,
        "trimmed": True,
        "trim_start_sec": round(trim_start, 2),
        "trim_end_sec": round(trim_end, 2),
        "trimmed_leading_sec": round(trim_start, 2),
        "trimmed_trailing_sec": round(duration - trim_end, 2),
        "trim_duration_sec": round(trim_end - trim_start, 2),
    }


def build_publish_command(
    tc: Toolchain,
    src: Path,
    temp_out: Path,
    info: MediaInfo,
    encoder: str,
    max_height: int,
    fps: int,
    trim_start: Optional[float] = None,
    trim_duration: Optional[float] = None,
    use_loudnorm: bool = True,
    track: int = 0,
) -> list[str]:
    max_width = int(round(max_height * 16 / 9))
    if max_width % 2 != 0:
        max_width += 1
    pix_fmt = "nv12" if encoder == "h264_qsv" else "yuv420p"
    vf = (
        f"fps={fps},"
        f"scale=w=min({max_width}\\,iw):h=min({max_height}\\,ih):"
        "force_original_aspect_ratio=decrease:force_divisible_by=2,"
        f"format={pix_fmt}"
    )
    cmd = [
        tc.ffmpeg,
        "-y",
        "-nostdin",
        "-hide_banner",
        "-loglevel",
        "error",
        "-nostats",
        "-progress",
        "pipe:1",
        "-xerror",
    ]
    if trim_start is not None and trim_start > 0:
        cmd.extend(["-ss", f"{trim_start:.3f}"])
    cmd.extend(["-i", str(src), "-map", "0:V:0"])
    if info.has_audio:
        cmd.extend(["-map", f"0:a:{track}"])
    if trim_duration is not None and trim_duration > 0:
        cmd.extend(["-t", f"{trim_duration:.3f}"])
    cmd.extend(["-filter:v", vf])
    cmd.extend(publish_encoder_args(encoder))
    if info.has_audio:
        af = "aresample=async=1:first_pts=0"
        if use_loudnorm:
            af = f"{af},loudnorm=I=-16:TP=-1.5:LRA=11"
        cmd.extend(
            [
                "-filter:a",
                af,
                "-c:a",
                "aac",
                "-b:a",
                PUBLISH_AUDIO_BITRATE,
            ]
        )
    cmd.extend(["-movflags", "+faststart", str(temp_out)])
    return cmd


def run_ffmpeg_with_progress(
    cmd: list[str],
    total_duration: Optional[float],
    encoder: str,
    label: str,
    interval_sec: float = 5.0,
    timeout: Optional[int] = None,
) -> tuple[int, str]:
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=creation_flags(),
    )
    assert proc.stdout is not None
    assert proc.stderr is not None

    timed_out = threading.Event()
    timer: Optional[threading.Timer] = None
    if timeout is not None and timeout > 0:

        def _kill_on_timeout() -> None:
            timed_out.set()
            try:
                proc.kill()
            except Exception:
                pass

        timer = threading.Timer(timeout, _kill_on_timeout)
        timer.daemon = True
        timer.start()

    errors = []
    drain = threading.Thread(target=lambda: errors.append(proc.stderr.read()), daemon=True)
    drain.start()
    last_emit = 0.0
    last_pct = -1
    cur_sec: Optional[float] = None
    cur_speed: str = ""
    total_hms = format_hms(total_duration) if total_duration else "?"

    try:
        for raw_line in proc.stdout:
            line = raw_line.strip()
            if line.startswith("out_time_us=") or line.startswith("out_time_ms="):
                val = line.split("=", 1)[1].strip()
                if val.isdigit():
                    cur_sec = int(val) / 1_000_000.0
            elif line.startswith("speed="):
                cur_speed = line.split("=", 1)[1].strip()
            elif line.startswith("progress="):
                state = line.split("=", 1)[1].strip()
                now = time.monotonic()
                pct = (
                    min(100, int(round((cur_sec / total_duration) * 100)))
                    if (cur_sec is not None and total_duration and total_duration > 0)
                    else None
                )
                should_emit = (
                    state == "end"
                    or (now - last_emit >= interval_sec)
                    or (pct is not None and pct >= last_pct + 10)
                )
                if should_emit and cur_sec is not None:
                    pct_txt = f"{pct}% " if pct is not None else ""
                    spd_txt = f" speed={cur_speed}" if cur_speed else ""
                    print(
                        f"[publish] {label}: {pct_txt}({format_hms(cur_sec)} / {total_hms}){spd_txt} [{encoder}]",
                        file=sys.stderr,
                        flush=True,
                    )
                    last_emit = now
                    if pct is not None:
                        last_pct = pct
        rc = proc.wait()
        drain.join()
        stderr_text = "".join(errors)
        if timed_out.is_set():
            raise ToolError(
                "timeout",
                f"FFmpeg publish timed out after {timeout}s",
                timeout_sec=timeout,
                encoder=encoder,
            )
        return rc, stderr_text or ""
    except ToolError:
        raise
    except BaseException:
        try:
            proc.kill()
            proc.wait(timeout=5)
        except Exception:
            pass
        raise
    finally:
        if timer is not None:
            timer.cancel()


def cmd_publish(tc: Toolchain, args: argparse.Namespace) -> dict[str, Any]:
    timeout_sec = resolve_timeout(args, None)
    src = Path(args.input).resolve()
    info = probe_media(tc, src, timeout=min(timeout_sec, 30) if timeout_sec else 30)
    snapshot = capture_snapshot(src)
    if not info.has_video:
        raise ToolError("ffmpeg_error", f"No video stream found in {src}", path=str(src))

    final_path = Path(args.output).absolute()
    if final_path.suffix.lower() != ".mp4":
        final_path = final_path.with_suffix(".mp4")
    final_path.parent.mkdir(parents=True, exist_ok=True)

    check_dest(final_path, src)
    if info.has_audio:
        select_track(info, args.track)
    if args.exact and final_path.exists():
        raise ToolError("path_conflict", "Output already exists")
    if args.silence_pad < 0 or args.silence_min <= 0:
        raise ValueError("Invalid silence parameters")
    max_height = int(args.max_height)
    fps = int(args.fps)
    if max_height < 120 or fps < 1:
        raise ToolError("invalid_args", "--max-height must be >= 120 and --fps must be >= 1")

    use_loudnorm = not bool(args.no_loudnorm)
    trim_info: dict[str, Any] = {"enabled": bool(args.trim_silence), "trimmed": False}
    trim_start: Optional[float] = None
    trim_duration: Optional[float] = None
    expected_duration = info.duration

    if args.mix:
        if args.trim_silence or args.preview_trim:
            raise ValueError("Check edge trimming on a verified premix instead of a single track")
        if len(set(args.mix)) != len(args.mix) or len(args.mix) < 2:
            raise ValueError("Specify two or more distinct --mix tracks")
        for i in args.mix:
            select_track(info, i)
    if args.trim_silence or args.preview_trim:
        if not info.has_audio:
            trim_info["reason"] = "no_audio_stream"
        else:
            trim_info = detect_edge_silence(
                tc,
                src,
                info.duration,
                float(args.silence_db),
                float(args.silence_min),
                float(args.silence_pad),
                timeout=timeout_sec,
                track=args.track,
            )
            if trim_info.get("trimmed"):
                trim_start = float(trim_info["trim_start_sec"])
                trim_duration = float(trim_info["trim_duration_sec"])
                expected_duration = trim_duration

    if args.preview_trim:
        return dict(ok=True, input=str(src), trim_silence=trim_info)
    encoder = "libx264" if args.cpu else detect_video_encoder(tc)
    fallback_used = False
    temp_out = make_temp_sibling(final_path)

    def attempt(enc: str) -> tuple[int, str]:
        if temp_out.exists():
            temp_out.unlink(missing_ok=True)
        print(
            f"[publish] start: {src.name} -> {final_path.name} ({max_height}p, {fps}fps, {enc})",
            file=sys.stderr,
            flush=True,
        )
        cmd = build_publish_command(
            tc,
            src,
            temp_out,
            info,
            enc,
            max_height,
            fps,
            trim_start=trim_start,
            trim_duration=trim_duration,
            use_loudnorm=use_loudnorm,
            track=args.track,
        )
        if args.mix:
            # Put separate microphones on the common presentation timeline before mixing.
            streams = ";".join(f"[0:a:{i}]aresample=async=1:first_pts=0[a{i}]" for i in args.mix)
            labels = "".join(f"[a{i}]" for i in args.mix)
            k = cmd.index("-filter:a")
            af = cmd[k + 1]
            del cmd[k : k + 2]
            cmd[cmd.index(f"0:a:{args.track}")] = "[mixed]"
            cmd[-1:-1] = [
                "-filter_complex",
                streams
                + ";"
                + labels
                + f"amix=inputs={len(args.mix)}:duration=longest,"
                + af
                + "[mixed]",
            ]
        return run_ffmpeg_with_progress(cmd, expected_duration, enc, src.name, timeout=timeout_sec)

    try:
        rc, err = attempt(encoder)
        if rc != 0 and encoder != "libx264":
            print(
                f"[publish] {encoder} failed, falling back to libx264...",
                file=sys.stderr,
                flush=True,
            )
            fallback_used = True
            encoder = "libx264"
            rc, err = attempt(encoder)
        if rc != 0:
            raise ToolError(
                "encoder_error",
                f"FFmpeg publish failed ({encoder}): {err.strip()}",
                encoder=encoder,
                fallback_used=fallback_used,
            )

        ensure_input_unchanged(src, snapshot)
        out_info = validate_media_output(
            tc,
            temp_out,
            require_video=True,
            require_audio=info.has_audio,
            expected_duration=expected_duration,
        )
        if (
            out_info.height > max_height
            or out_info.width > round(max_height * 16 / 9) + 1
            or abs((out_info.fps or 0) - fps) > 0.1
        ):
            raise ToolError("encoder_error", "Unexpected publication geometry or FPS")
        validate_sync(out_info, expected_duration)
        ensure_input_unchanged(src, snapshot)
        committed = safe_commit(temp_out, final_path, exact=args.exact)
        out_mb = round(committed.stat().st_size / (1024 * 1024), 2)
        print(
            f"[publish] done: {committed.name} ({out_mb} MB, {format_hms(out_info.duration)})",
            file=sys.stderr,
            flush=True,
        )
        return {
            "ok": True,
            "input": str(src),
            "output": str(committed),
            "encoder": encoder,
            "fallback_used": fallback_used,
            "loudnorm": use_loudnorm if info.has_audio else False,
            "trim_silence": trim_info,
            "source_start_ms": ms(trim_start or 0),
            "track": args.mix or (args.track if info.has_audio else None),
            "input_size_mb": round(info.size_bytes / (1024 * 1024), 2),
            "output_size_mb": out_mb,
            "duration_sec": round(out_info.duration, 2) if out_info.duration is not None else None,
            "duration_hms": format_hms(out_info.duration),
            "width": out_info.width,
            "height": out_info.height,
            "fps": out_info.fps,
        }
    except BaseException:
        if temp_out.exists():
            temp_out.unlink(missing_ok=True)
        raise


class JsonParser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError(message)


def fingerprint(path):
    stat = path.stat()
    return [stat.st_size, stat.st_mtime_ns, str(stat.st_ino)]


def atomic_text(path, text):
    tmp = make_temp_sibling(path)
    try:
        with tmp.open("x", encoding="utf-8", newline="\n") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def owned(root, path):
    path = Path(path).absolute()
    if not path.is_relative_to(root) or ".." in path.parts:
        raise ToolError("path_conflict", "Not a session path", path=str(path))
    cur = path
    while cur != root:
        if cur.is_symlink() or (
            cur.exists() and getattr(cur.lstat(), "st_file_attributes", 0) & 1024
        ):
            raise ToolError("path_conflict", "Session link rejected", path=str(cur))
        cur = cur.parent
    if not path.resolve().is_relative_to(root):
        raise ToolError("path_conflict", "Unexpected session path")
    return path


def save_job(args):
    atomic_text(args.root / "manifest.json", json.dumps(args.job, ensure_ascii=False, indent=2))


def remember(args, path):
    p = owned(args.root, path)
    if not p.is_file() or p.name in ("manifest.json", ".lock"):
        raise ValueError("Expected a regular task file")
    args.job["owned"][str(p.relative_to(args.root))] = fingerprint(p)


def record_part(args, item):
    remember(args, item["path"])
    args.job["parts"].append(item)
    save_job(args)


def job_root(value):
    p = Path(value).absolute()
    if p.name == "manifest.json":
        p = p.parent
    if (
        p.parent != Path(tempfile.gettempdir()).resolve()
        or not re.fullmatch("agentic-video-review_[a-f0-9]{32}", p.name)
        or p.resolve() != p
        or p.is_symlink()
        or getattr(p.lstat(), "st_file_attributes", 0) & 1024
    ):
        raise ToolError("path_conflict", "Expected original session directory in Temp")
    return p


@contextmanager
def job_context(args):
    value = getattr(args, "session", None)
    if not value:
        yield
        return
    root = args.root = job_root(value)
    manifest = owned(root, root / "manifest.json")
    lock = owned(root, root / ".lock")
    with lock.open("r+b") as f:
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise ToolError("session_busy", "Another writer is active")
        job = args.job = json.loads(manifest.read_text(encoding="utf8"))
        if job["id"] != root.name or job["version"] != 1:
            raise ValueError("Session mismatch")
        src = Path(job["source"])
        action = getattr(args, "action", None)
        if action != "clean":
            if not src.is_file() or fingerprint(src) != job["identity"]:
                raise ToolError(
                    "input_changed", "Original missing or modified; do not reuse this session"
                )
            if getattr(args, "input", None) and Path(args.input).resolve() != src:
                raise ValueError("This session belongs to a different source")
        if args.command in ("clip", "audio", "grid", "frame", "scenes"):
            if getattr(args, "output", None):
                owned(root, args.output)
            elif args.command in ("clip", "audio", "frame"):
                args.output_dir = str(owned(root, args.output_dir or root / args.command))
            elif not getattr(args, "no_sheet", False):
                args.output = str(owned(root, root / f"{args.command}_{uuid.uuid4().hex[:8]}.jpg"))
            if args.command == "scenes":
                args.candidates = str(owned(root, args.candidates or root / "candidates.json"))
        yield
    if action == "clean":
        lock.unlink()
        manifest.unlink()
        root.rmdir()


def missing(needed, intervals):
    gaps = []
    for lo, hi in needed:
        for a, b in sorted(intervals):
            if a >= hi:
                break
            if a > lo:
                gaps.append([lo, a])
            lo = max(lo, b)
        if lo < hi:
            gaps.append([lo, hi])
    return gaps


def report(args):
    job = args.job
    gaps = {}
    for layer, ranges in job["required"].items():
        gaps[layer] = missing(
            ranges,
            [
                v["source_ms"]
                for v in job["events"]
                if v["layer"] == layer and v["stage"] == "studied"
            ],
        )
    return dict(
        ok=True,
        session=str(args.root),
        manifest=str(args.root / "manifest.json"),
        source=job["source"],
        duration_ms=job["duration_ms"],
        required=job["required"],
        gaps=gaps,
        covered=bool(gaps) and not any(gaps.values()),
        status=job["status"],
        parts=len(job["parts"]),
        publication=job.get("publication"),
        transcript={
            k: v
            for k, v in job.get("transcript", {}).items()
            if k not in ("ids", "flags", "part_hashes")
        }
        or None,
        invalid_files=[
            k
            for k, fp in job["owned"].items()
            if not (p := owned(args.root, args.root / k)).is_file() or fingerprint(p) != fp
        ],
    )


def cmd_session(tc, args):
    if args.action == "new":
        if not args.input or args.session:
            raise ValueError("session new INPUT")
        src = Path(args.input).resolve()
        info = probe_media(tc, src)
        root = args.root = Path(tempfile.gettempdir()).resolve() / (
            "agentic-video-review_" + uuid.uuid4().hex
        )
        root.mkdir(mode=0o700)
        (root / ".lock").write_bytes(b"0")
        (root / "parts").mkdir()
        args.job = dict(
            version=1,
            id=root.name,
            source=str(src),
            identity=fingerprint(src),
            duration_ms=ms(info.duration) if info.duration else None,
            origin=info.origin,
            streams=info.streams,
            status="active",
            required={},
            events=[],
            parts=[],
            owned={},
        )
        save_job(args)
    elif not args.session:
        raise ValueError("Specify --session DIR")
    elif args.action == "clean":
        if not args.finished:
            raise ValueError("Only clean a finished task with --finished")
        root = args.root
        files = []
        dirs = []
        for base, folders, names in os.walk(root, topdown=True, followlinks=False):
            for folder in folders:
                dirs.append(owned(root, Path(base) / folder))
            for name in names:
                p = owned(root, Path(base) / name)
                if p in (root / "manifest.json", root / ".lock"):
                    continue
                if args.job["owned"].get(str(p.relative_to(root))) != fingerprint(p):
                    raise ToolError(
                        "path_conflict",
                        "Unknown or modified file; review before cleanup",
                        path=str(p),
                    )
                files.append(p)
        for p in files:
            p.unlink()
        for p in reversed(dirs):
            p.rmdir()
        return dict(ok=True, removed=str(root))
    elif args.action == "register":
        if not args.file:
            raise ValueError("Specify --file for each new task artifact")
        for path in args.file:
            remember(args, path)
        save_job(args)
    elif args.action in ("pause", "resume"):
        args.job["status"] = "paused" if args.action == "pause" else "active"
        save_job(args)
    return report(args)


def clock_map(args):
    if args.part:
        if not args.session:
            raise ValueError("Use --part with --session")
        path = owned(args.root, args.part)
        item = next((x for x in args.job["parts"] if Path(x["path"]) == path), None)
        if not item or fingerprint(path) != item["fingerprint"]:
            raise ToolError("input_changed", "Missing or modified mapped part")
        return (
            item["source_start_ms"],
            Fraction(*item["speed"]),
            item["source_end_ms"],
            item["duration_ms"],
        )
    length = args.job["duration_ms"] if args.session else None
    if args.base_ms < 0:
        raise ValueError("Negative offset")
    return args.base_ms, ratio(args.speed), length, None


def cmd_time(tc, args):
    if args.batch_ms:
        times = args.batch_ms
        args.batch_ms = None
        result = []
        for t in times:
            args.at_ms = t
            result.append(cmd_time(tc, args))
        return dict(ok=True, times=result)
    if args.at_ms is None:
        raise ValueError("Provide --at-ms or --batch-ms")
    base, speed, end, duration = clock_map(args)
    if min(args.at_ms, args.window_ms, args.trim_ms) < 0:
        raise ValueError("Times must be nonnegative")
    if args.from_source:
        source = args.at_ms
        at = round((source - base) / speed)
    else:
        at = args.at_ms + args.window_ms
        source = base + round(at * speed)
    if source < base or (end and source > end) or (duration and at > duration):
        raise ValueError("Outside mapped time range")
    pub = args.job.get("publication") if args.session else None
    cut = pub["source_start_ms"] if pub else args.trim_ms
    finish = pub["source_end_ms"] if pub else args.trim_end_ms
    dest = source - cut if source >= cut and (finish is None or source < finish) else None
    return dict(
        ok=True,
        source_ms=source,
        source_hms=stamp(source),
        file_ms=at,
        publication_ms=dest,
        publication_hms=stamp(dest) if dest is not None else None,
    )


def cmd_coverage(tc, args):
    job = args.job
    if args.action == "status":
        return report(args)
    if not args.layer:
        raise ValueError("Specify layer, e.g. audio:0, frames or transcript")
    base, speed, end, duration = clock_map(args)
    a = args.start_ms
    b = args.end_ms if args.end_ms is not None else (duration or job["duration_ms"])
    if b is None or a < 0 or b <= a or (duration and a >= duration):
        raise ValueError("Invalid or missing interval")
    if args.action == "plan":
        if args.fps is not None and not 0 < args.fps <= 24:
            raise ValueError("FPS outside App range (0,24]")
        if args.layer == "frames" and not args.fps:
            raise ValueError("Provide --fps for frames")
        limit = math.floor(600000 / args.fps) if args.fps else 1800000
        if args.layer != "frames" or args.with_audio:
            limit = min(limit, 1800000)
        if duration:
            b = min(b, duration)
        elif end:
            b = min(b, math.ceil((end - base) / speed))
        if a >= b:
            raise ValueError("No media in requested range")
        intervals = [[i, min(i + limit, b)] for i in range(a, b, limit)]
        result = dict(ok=True, count=len(intervals), file_ms=[a, b], max_window_ms=limit)
        if len(intervals) > 32:
            listing = write_new(args.root / "windows.json", json.dumps(intervals))
            remember(args, listing)
            save_job(args)
            return dict(result, windows_path=str(listing))
        return dict(result, windows=intervals)
    if args.action == "add" and args.end_ms is None:
        raise ValueError("Supply the actual --end-ms from the tool result")
    if args.action == "require":
        if args.part or args.base_ms or speed != 1 or (end and b > end):
            raise ValueError("Set requirements in source ms")
        job["required"].setdefault(args.layer, []).append([a, b])
    else:
        if args.stage == "studied" and not args.note:
            raise ValueError("Add --note with evidence or observation references")
        local_end = min(b, duration) if duration else b
        lo = base + math.ceil(a * speed)
        hi = base + math.floor(local_end * speed)
        if end:
            hi = min(hi, end)
        if hi <= lo:
            raise ValueError("No coverage within source")
        job["events"].append(
            dict(
                layer=args.layer,
                stage=args.stage,
                file_ms=[a, b],
                source_ms=[lo, hi],
                part=args.part,
                note=args.note,
                fps=args.fps,
            )
        )
    save_job(args)
    return report(args)


def convert_part(args):
    """Map all timestamps in a file without returning the speech through chat."""
    if not args.part or args.parts or args.window_ms < 0:
        raise ValueError("Use --convert RAW --part MEDIA with a nonnegative offset")
    base, speed, end, duration = clock_map(args)
    item = next(f for f in args.job["parts"] if Path(f["path"]) == owned(args.root, args.part))
    a, b = item["core_ms"]
    raw = owned(args.root, args.convert)
    if not re.fullmatch(r"raw-[\w-]+\.md", raw.name) or raw.parent != args.root:
        raise ValueError("Expected session/raw-N.md")
    rows = []
    context = []
    previous = -1
    for n, line in enumerate(raw.read_text(encoding="utf-8-sig").splitlines(), 1):
        if not line.strip():
            continue
        m = re.fullmatch(r"\[([0-9:.]+)\]\s+(.+)", line.strip())
        if not m:
            raise ValueError(f"Bad line {n} in raw transcript")
        t = ms(parse_timestamp(m[1])) + args.window_ms
        at = base + round(t * speed)
        if t >= duration or at >= end or t < previous:
            raise ValueError(f"Time outside media or out of order at line {n}")
        previous = t
        if not a <= at < b:
            context.append(n)
            continue
        rows.append(f"[{stamp(at)}] {m[2]}")
    if not rows:
        raise ValueError("No utterance inside the core. Check silence or timestamps")
    path = owned(args.root, args.root / "parts" / f"{a}-{b}.md")
    tmp = make_temp_sibling(path)
    try:
        tmp.write_text("\n".join(rows) + "\n", encoding="utf8")
        safe_commit(tmp, path, exact=True)
    finally:
        tmp.unlink(missing_ok=True)
    remember(args, path)
    remember(args, raw)
    save_job(args)
    return dict(ok=True, path=str(path), count=len(rows), overlap_lines=context)


def cmd_transcript(tc, args):
    """Assemble source-timed Markdown. Detect candidates for review, never invent speech."""
    if args.convert:
        return convert_part(args)
    if not args.parts or args.part:
        raise ValueError("Pass all source-timed part files")
    job = args.job
    root = args.root
    start = args.start_ms
    end = args.end_ms if args.end_ms is not None else job["duration_ms"]
    if not end or start < 0 or end <= start or (job["duration_ms"] and end > job["duration_ms"]):
        raise ValueError("Invalid transcript scope")
    parts = []
    for path in args.parts:
        p = owned(root, path)
        m = re.fullmatch(r"(\d+)-(\d+)\.md", p.name)
        if not m or p.parent != root / "parts":
            raise ValueError("Use session/parts/STARTMS-ENDMS.md")
        a, b = map(int, m.groups())
        if a >= b or a < start or b > end or any(max(a, l) < min(b, h) for l, h, _ in parts):
            raise ValueError(
                "Part cores must be distinct, ordered in source time and non-overlapping"
            )
        parts.append((a, b, p))
    parts.sort()
    gaps = missing([[start, end]], [(a, b) for a, b, _ in parts])
    issues = []
    rows = []
    links = {}
    prev = None
    hashes = {}
    for a, b, p in parts:
        raw = p.read_text(encoding="utf-8-sig")
        hashes[p.name] = hashlib.sha256(raw.encode()).hexdigest()
        if not raw.strip():
            raise ValueError(f"Empty part {p.name}")
        for n, line in enumerate(raw.splitlines(), 1):
            if not line.strip():
                continue
            m = re.fullmatch(r"(?:\[\d+\]\s*)?\[([0-9:.]+)\]\s+(.+)", line.strip())
            if not m:
                raise ValueError(f"{p.name}:{n} expected [HH:MM:SS.mmm] Speaker: speech")
            t = ms(parse_timestamp(m[1]))
            if not a <= t < b or (rows and t < rows[-1][0]):
                raise ValueError(f"{p.name}:{n} timestamp out of order or outside core")
            body = m[2].strip()
            if (
                prev
                and prev[0] != p.name
                and t - prev[1] < 15000
                and prev[2].casefold() == body.casefold()
            ):
                issues.append([t, "possible repeated seam", p.name, n])
            if re.search(r"[\x00-\x08\x0b-\x1f\u200b\u202a-\u202e\u2066-\u2069]", body):
                issues.append([t, "hidden control character", p.name, n])
            if body != "[тишина]":
                rows.append((t, body))
                links[f"{p.name}:{n}"] = len(rows)
                prev = (p.name, t, body)
    if args.check_silence:
        info = probe_media(tc, Path(job["source"]))
        select_track(info, args.track)
        pauses = silence_ranges(tc, info.path, args.track, start, end, resolve_timeout(args, 600))
        for t, body in rows:
            if any(l + 600 < t < r - 600 for l, r in pauses):
                issues.append([t, "check against source audio", body[:90]])
    if args.final:
        # Only required speech tracks, clipped to this transcript's scope.
        speech_gaps = {}
        heard = []
        for layer, ranges in job["required"].items():
            if layer.split(":")[0] != "audio":
                continue
            needed = [[max(a, start), min(b, end)] for a, b in ranges if a < end and b > start]
            if needed:
                studied = [e["source_ms"] for e in job["events"]
                           if e["layer"] == layer and e["stage"] == "studied"]
                heard.extend(studied)
                speech_gaps[layer] = missing(needed, studied)
        uncovered = missing([[start, end]], heard)
        if (not args.reviewed or not args.check_silence or gaps
                or uncovered or any(speech_gaps.values())):
            raise ToolError(
                "incomplete_coverage",
                "Check required audio, review seams and pass --reviewed --check-silence",
                speech_gaps=speech_gaps,
                uncovered_audio=uncovered,
                gaps=gaps,
            )
        if issues and not args.accept_checked_flags:
            raise ToolError(
                "review_required", "Inspect flagged lines before finalizing", flags=issues[:20]
            )
    status = "проверено" if args.final else "в работе"
    text = [
        "# Расшифровка",
        f"Источник: {Path(job['source']).name}",
        f"Шкала: оригинал, {stamp(start)}–{stamp(end)}",
        f"Статус: {status}",
        "",
    ]
    text.extend(f"[{i:05d}] [{stamp(t)}] {body}" for i, (t, body) in enumerate(rows, 1))
    path = owned(root, root / "transcript.md")
    if path.exists() and job["owned"].get(path.name) != fingerprint(path):
        raise ToolError(
            "path_conflict", "Existing transcript not owned or modified. Preserve it first."
        )
    if job.get("transcript", {}).get("final") and not args.replace_review:
        raise ToolError(
            "path_conflict",
            "Already finalized. Use --replace-review only after checking revisions.",
        )
    ensure_identity(args)
    atomic_text(path, "\n".join(text) + "\n")
    for _, _, p in parts:
        remember(args, p)
    remember(args, path)
    job["transcript"] = dict(
        path=str(path),
        final=args.final,
        count=len(rows),
        scope_ms=[start, end],
        gaps=gaps,
        flags=issues,
        part_hashes=hashes,
        ids=links,
    )
    save_job(args)
    return dict(
        ok=True,
        path=str(path),
        final=args.final,
        count=len(rows),
        gaps=gaps,
        flags=issues[:20],
        total_flags=len(issues),
        manifest=str(root / "manifest.json"),
    )


def ensure_identity(args):
    if fingerprint(Path(args.job["source"])) != args.job["identity"]:
        raise ToolError("input_changed", "Session source changed")


def finish_result(args, payload):
    if getattr(args, "job", None) and args.command in (
        "frame",
        "grid",
        "scenes",
        "publish",
        "audio",
        "clip",
    ):
        ensure_identity(args)
        if args.command == "publish" and args.preview_trim:
            return payload
        if args.command == "publish":
            args.job["publication"] = dict(
                path=payload["output"],
                source_start_ms=payload["source_start_ms"],
                source_end_ms=ms(payload["trim_silence"]["trim_end_sec"])
                if payload["trim_silence"].get("trimmed")
                else args.job["duration_ms"],
            )
        else:
            for k in ("output", "candidates"):
                if payload.get(k):
                    remember(args, payload[k])
            if args.command == "frame":
                for x in payload.get("files", []):
                    remember(args, x["output"])
        save_job(args)
    for k in ("files", "cells", "scenes"):
        if len(payload.get(k, [])) > 32:
            folder = (
                args.root
                if getattr(args, "root", None)
                else Path(tempfile.mkdtemp(prefix="avr_list_"))
            )
            listing = write_new(
                folder / (k + ".json"), json.dumps(payload.pop(k), ensure_ascii=False)
            )
            payload[k + "_path"] = str(listing)
            if getattr(args, "job", None):
                remember(args, listing)
                save_job(args)
    return payload


def build_parser() -> argparse.ArgumentParser:
    parser = JsonParser(
        prog="video_tool.py",
        description="Native FFmpeg helper for agentic video review and optional MP4 publishing.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_probe = sub.add_parser("probe", help="Inspect video/audio metadata as JSON.")
    p_probe.add_argument("input", help="Path to input video/audio file.")
    p_probe.add_argument(
        "--timeout", type=int, default=0, help="FFmpeg/ffprobe timeout in seconds (0 = default)."
    )

    p_audio = sub.add_parser("audio", help="Extract normalized mono audio for fast review.")
    p_audio.add_argument("input", help="Path to input media file.")
    p_audio.add_argument("--output-dir", default=None, help="Output directory (default: Temp).")
    p_audio.add_argument(
        "--speed", type=float, default=DEFAULT_AUDIO_SPEED, help="Audio speed (default: 1.0)."
    )
    p_audio.add_argument(
        "--bitrate", default=DEFAULT_AUDIO_BITRATE, help="Audio bitrate (default: 48k)."
    )
    p_audio.add_argument(
        "--format", choices=["mp3", "m4a"], default="mp3", help="Output audio format."
    )
    p_audio.add_argument(
        "--chunk-minutes",
        type=float,
        default=DEFAULT_AUDIO_CHUNK_MINUTES,
        help="Target maximum playback minutes including overlap (default 20, 0 disables this split only).",
    )
    p_audio.add_argument(
        "--timeout", type=int, default=0, help="FFmpeg timeout in seconds (0 = default)."
    )

    p_grid = sub.add_parser("grid", help="Build a contact sheet with burned timecodes.")
    p_grid.add_argument("input", help="Path to input video file.")
    p_grid.add_argument("--start", required=True, help="Start timestamp (sec, MM:SS, or HH:MM:SS).")
    p_grid.add_argument("--end", required=True, help="End timestamp (sec, MM:SS, or HH:MM:SS).")
    p_grid.add_argument("--cols", type=int, default=3, help="Grid columns (default: 3).")
    p_grid.add_argument("--rows", type=int, default=3, help="Grid rows (default: 3).")
    p_grid.add_argument(
        "--tile-width", type=int, default=480, help="Width per tile in px (default: 480)."
    )
    p_grid.add_argument("--output", default=None, help="Output JPEG path (default: Temp).")
    p_grid.add_argument(
        "--timeout", type=int, default=0, help="FFmpeg timeout in seconds (0 = default)."
    )

    p_scenes = sub.add_parser(
        "scenes", help="Detect scene/slide changes and build a contact sheet."
    )
    p_scenes.add_argument("input", help="Path to input video file.")
    p_scenes.add_argument("--start", default="0", help="Start timestamp (default: 0).")
    p_scenes.add_argument("--end", default=None, help="End timestamp (default: full duration).")
    p_scenes.add_argument(
        "--threshold", type=float, default=10.0, help="FFmpeg scdet threshold (default: 10.0)."
    )
    p_scenes.add_argument(
        "--min-gap",
        type=float,
        default=2.0,
        help="Min seconds between kept scene cuts (default: 2.0).",
    )
    p_scenes.add_argument(
        "--max-frames",
        type=int,
        default=24,
        help="Max frames before uniform subsampling (default: 24).",
    )
    p_scenes.add_argument(
        "--strategy",
        choices=["auto", "scdet", "interval"],
        default="auto",
        help="Scene selection strategy (default: auto).",
    )
    p_scenes.add_argument("--cols", type=int, default=4, help="Contact sheet columns (default: 4).")
    p_scenes.add_argument(
        "--tile-width", type=int, default=480, help="Width per tile in px (default: 480)."
    )
    p_scenes.add_argument(
        "--output", default=None, help="Output contact sheet JPEG path (default: Temp)."
    )
    p_scenes.add_argument(
        "--no-sheet",
        action="store_true",
        help="Return scene timestamps JSON only without building JPEG.",
    )
    p_scenes.add_argument(
        "--timeout", type=int, default=0, help="FFmpeg timeout in seconds (0 = default)."
    )

    p_frame = sub.add_parser("frame", help="Extract one or more crisp frames at exact timestamps.")
    p_frame.add_argument("input", help="Path to input video file.")
    p_frame.add_argument(
        "--at",
        action="append",
        nargs="+",
        required=True,
        help="One or more timestamps (sec, MM:SS, or HH:MM:SS). Repeat --at or pass multiple values.",
    )
    p_frame.add_argument("--width", type=int, default=0, help="Target width in px (0 = native).")
    p_frame.add_argument(
        "--output", default=None, help="Output JPEG path for single frame (default: Temp)."
    )
    p_frame.add_argument(
        "--output-dir", default=None, help="Output directory for batch frames (default: Temp)."
    )
    p_frame.add_argument(
        "--timeout", type=int, default=0, help="FFmpeg timeout in seconds (0 = default)."
    )

    p_pub = sub.add_parser(
        "publish", help="Transcode any video to MP4 (720p, 30 fps, 1.0x, faststart)."
    )
    p_pub.add_argument("input", help="Path to input video file.")
    p_pub.add_argument("--output", required=True, help="Destination MP4 file path.")
    p_pub.add_argument(
        "--max-height", type=int, default=PUBLISH_MAX_HEIGHT, help="Max height (default: 720)."
    )
    p_pub.add_argument("--fps", type=int, default=PUBLISH_FPS, help="Target FPS (default: 30).")
    p_pub.add_argument(
        "--no-overwrite", action="store_true", help="Append suffix instead of overwriting."
    )
    p_pub.add_argument(
        "--trim-silence", action="store_true", help="Trim leading and trailing silence only."
    )
    p_pub.add_argument(
        "--silence-db", type=float, default=-35.0, help="Silence threshold in dB (default: -35.0)."
    )
    p_pub.add_argument(
        "--silence-min",
        type=float,
        default=0.4,
        help="Min edge silence duration in sec (default: 0.4).",
    )
    p_pub.add_argument(
        "--silence-pad",
        type=float,
        default=0.25,
        help="Padding to preserve around speech edges (default: 0.25).",
    )
    p_pub.add_argument(
        "--no-loudnorm", action="store_true", help="Disable EBU R128 loudnorm audio normalization."
    )
    p_pub.add_argument(
        "--timeout", type=int, default=0, help="FFmpeg timeout in seconds (0 = no publish timeout)."
    )

    clip = sub.add_parser("clip", help="Prepare a bounded synchronized MP4 for analysis")
    clip.add_argument("input")
    clip.add_argument("--output-dir")
    clip.add_argument("--speed", type=float, default=1)
    clip.add_argument(
        "--chunk-minutes", type=float, default=0, help="Playback minutes per file, 0 for size-based"
    )
    clip.add_argument("--height", type=int, default=480)
    clip.add_argument("--fps", type=float, default=12)
    clip.add_argument("--video-kbps", type=int, default=550)
    clip.add_argument("--bitrate", default="64k", help="Audio bitrate")
    clip.add_argument("--mute", action="store_true")
    clip.add_argument("--timeout", type=int, default=0)
    for c in (clip, p_audio):
        c.add_argument("--start", default="0")
        c.add_argument("--end")
        c.add_argument("--max-bytes", type=int, default=90000000)
        c.add_argument(
            "--overlap",
            type=float,
            default=6,
            help="Shared source seconds, capped at 25 percent of part",
        )
        c.add_argument("--no-pauses", action="store_true", help="Do not search for nearby silence")
        c.add_argument(
            "--natural", action="store_true", help="Keep native channels, sample rate and dynamics"
        )
    p_audio.add_argument("--no-loudnorm", action="store_true")
    for c in (clip, p_pub):
        c.add_argument("--cpu", action="store_true")
    for c in (p_audio, clip, p_pub):
        c.add_argument(
            "--track",
            type=int,
            default=0,
            help="Zero-based audio ordinal, not container stream index",
        )
    p_pub.add_argument(
        "--mix",
        nargs="+",
        type=int,
        help="Explicit audio ordinals to mix at their original offsets",
    )
    p_pub.add_argument(
        "--exact", action="store_true", help="Fail on collision instead of suffixing"
    )
    p_pub.add_argument(
        "--preview-trim", action="store_true", help="Only detect edge silence, no encoding"
    )
    p_frame.add_argument("--crop", help="width:height:x:y in displayed pixels, before scaling")
    p_scenes.add_argument("--candidates", help="JSON of transitions before thinning")
    session = sub.add_parser("session", help="One resumable Temp session per source")
    session.add_argument(
        "action", choices=["new", "status", "register", "pause", "resume", "clean"]
    )
    session.add_argument("input", nargs="?")
    session.add_argument("--file", action="append")
    session.add_argument("--finished", action="store_true")
    coverage = sub.add_parser(
        "coverage", help="Record source requirements and actual file intervals"
    )
    coverage.add_argument("action", choices=["require", "plan", "add", "status"])
    coverage.add_argument(
        "--with-audio", action="store_true", help="Respect joint audio and frame limits"
    )
    coverage.add_argument("--layer")
    coverage.add_argument(
        "--stage", choices=["requested", "received", "studied"], default="received"
    )
    coverage.add_argument("--note")
    coverage.add_argument("--fps", type=float)
    tm = sub.add_parser(
        "time", help="Convert a timestamp between derivative, original and publication"
    )
    times = tm.add_mutually_exclusive_group(required=True)
    times.add_argument("--at-ms", type=int)
    times.add_argument("--batch-ms", type=int, nargs="+")
    tm.add_argument("--window-ms", type=int, default=0, help="Only for window-relative timestamps")
    tm.add_argument("--trim-ms", type=int, default=0)
    tm.add_argument("--trim-end-ms", type=int)
    tm.add_argument("--from-source", action="store_true")
    for c in (tm, coverage):
        c.add_argument("--part", help="Path to a mapped media file in the session")
        c.add_argument("--speed", type=float, default=1)
        c.add_argument("--base-ms", type=int, default=0)
    transcript = sub.add_parser("transcript", help="Assemble source-timed parts/STARTMS-ENDMS.md")
    transcript.add_argument("parts", nargs="*")
    transcript.add_argument("--convert", help="Raw file-relative transcript in session root")
    transcript.add_argument("--part", help="Mapped file used for the raw transcript")
    transcript.add_argument("--window-ms", type=int, default=0)
    transcript.add_argument("--track", type=int, default=0)
    for flag in ("check-silence", "final", "reviewed", "accept-checked-flags", "replace-review"):
        transcript.add_argument("--" + flag, action="store_true")
    for c in (tm, coverage, session, transcript):
        c.add_argument("--timeout", type=int, default=0)
    for c in (coverage, transcript):
        c.add_argument("--start-ms", type=int, default=0)
        c.add_argument("--end-ms", type=int)
    for c in (session, coverage, tm, transcript, p_audio, clip, p_grid, p_frame, p_scenes, p_pub):
        c.add_argument(
            "--session", required=c in (coverage, transcript), help="Temp session directory"
        )

    return parser


def main(argv: list[str]) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf8")
        sys.stderr.reconfigure(encoding="utf8")
    try:
        args = build_parser().parse_args(argv)
        for key, value in vars(args).items():
            if isinstance(value, float) and not math.isfinite(value):
                raise ValueError("Non-finite number: " + key)
        if args.timeout < 0:
            raise ValueError("Negative timeout")
        if getattr(args, "input", None):
            src = Path(args.input).resolve()
            if not src.is_file():
                raise ToolError("file_not_found", "Input missing", path=str(src))
            for key in ("output", "candidates"):
                if getattr(args, key, None):
                    check_dest(Path(getattr(args, key)), src)
        needs_ffmpeg = (
            args.command not in ("coverage", "session", "time", "transcript")
            or getattr(args, "action", None) == "new"
            or getattr(args, "check_silence", False)
        )
        tc = resolve_toolchain() if needs_ffmpeg else None
        handlers = {
            "probe": cmd_probe,
            "audio": cmd_media,
            "clip": cmd_media,
            "grid": cmd_grid,
            "scenes": cmd_scenes,
            "frame": cmd_frame,
            "publish": cmd_publish,
            "session": cmd_session,
            "coverage": cmd_coverage,
            "time": cmd_time,
            "transcript": cmd_transcript,
        }
        with job_context(args):
            payload = finish_result(args, handlers[args.command](tc, args))
        print(json.dumps(payload, ensure_ascii=False))
        return 0

    except ToolError as exc:
        err_payload: dict[str, Any] = {"ok": False, "kind": exc.kind, "error": str(exc)}
        if exc.details:
            err_payload["details"] = exc.details
        print(json.dumps(err_payload, ensure_ascii=False), file=sys.stderr)
        return 1
    except FileNotFoundError as exc:
        err_payload = {"ok": False, "kind": "file_not_found", "error": str(exc)}
        print(json.dumps(err_payload, ensure_ascii=False), file=sys.stderr)
        return 1
    except OSError as exc:
        kind = (
            "disk_full"
            if exc.errno == errno.ENOSPC
            else "path_conflict"
            if isinstance(exc, FileExistsError)
            else "io_error"
        )
        print(json.dumps(dict(ok=False, kind=kind, error=str(exc))), file=sys.stderr)
        return 1
    except (ValueError, OverflowError, KeyError) as exc:
        err_payload = {"ok": False, "kind": "invalid_args", "error": str(exc)}
        print(json.dumps(err_payload, ensure_ascii=False), file=sys.stderr)
        return 1
    except Exception as exc:
        err_payload = {"ok": False, "kind": "unexpected_error", "error": str(exc)}
        print(json.dumps(err_payload, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
