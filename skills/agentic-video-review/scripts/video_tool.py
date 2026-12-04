#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Native FFmpeg media helper for the agentic-video-review skill.

Subcommands:
  probe   Inspect video/audio metadata and return JSON.
  audio   Extract mono normalized audio (1.0x by default) to Temp or output dir.
  grid    Build a contact sheet (e.g. 3x3) with burned timecodes for a time range.
  scenes  Detect scene/slide changes (scdet/interval) and build a contact sheet.
  frame   Extract one or more full-resolution frames at exact timestamps.
  publish Transcode any input video to MP4 (up to 720p, 30 fps, 1.0x, faststart).
"""

from __future__ import annotations

import argparse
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
from dataclasses import dataclass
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
    if len(parts) == 2:
        m, s = parts
        return int(m) * 60 + float(s)
    if len(parts) == 3:
        h, m, s = parts
        return int(h) * 3600 + int(m) * 60 + float(s)
    raise ValueError(f"Unsupported timestamp format: {value!r} (use seconds, MM:SS, or HH:MM:SS)")


def format_hms(seconds: Optional[float], force_hours: bool = False) -> str:
    if seconds is None or not math.isfinite(seconds) or seconds < 0:
        return "00:00"
    total = int(round(seconds))
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    if h > 0 or force_hours:
        return f"{h:02d}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"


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
            "format=duration,size:stream=index,codec_type,codec_name,width,height,r_frame_rate,avg_frame_rate,duration:stream_disposition=attached_pic:stream_tags",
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
    duration = f_dur if (f_dur is not None and f_dur > 0) else max(
        [d for d in (v_dur, a_dur) if d is not None], default=None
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


def unique_path(path: Path) -> Path:
    if not path.exists():
        return path
    for idx in range(2, 1000):
        cand = path.with_name(f"{path.stem}_{idx}{path.suffix}")
        if not cand.exists():
            return cand
    raise RuntimeError(f"Could not find free filename near {path}")


def safe_commit(temp_path: Path, final_path: Path, no_overwrite: bool = False) -> Path:
    final_path.parent.mkdir(parents=True, exist_ok=True)
    dest = unique_path(final_path) if no_overwrite else final_path
    os.replace(temp_path, dest)
    return dest


def validate_media_output(
    tc: Toolchain,
    out_path: Path,
    require_video: bool,
    require_audio: bool,
    expected_duration: Optional[float],
) -> MediaInfo:
    if not out_path.is_file() or out_path.stat().st_size == 0:
        raise ToolError("ffmpeg_error", f"Output file is missing or empty: {out_path}", path=str(out_path))
    info = probe_media(tc, out_path)
    if require_video and not info.has_video:
        raise ToolError("ffmpeg_error", f"Output video stream missing: {out_path}", path=str(out_path))
    if require_audio and not info.has_audio:
        raise ToolError("ffmpeg_error", f"Output audio stream missing: {out_path}", path=str(out_path))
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


def publish_encoder_args(encoder: str) -> list[str]:
    if encoder == "h264_nvenc":
        return [
            "-c:v",
            "h264_nvenc",
            "-preset",
            "p4",
            "-rc",
            "vbr",
            "-cq",
            "26",
            "-b:v",
            f"{PUBLISH_VIDEO_BITRATE_KBPS}k",
            "-maxrate",
            f"{PUBLISH_VIDEO_MAXRATE_KBPS}k",
            "-bufsize",
            f"{PUBLISH_VIDEO_MAXRATE_KBPS * 2}k",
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
            f"{PUBLISH_VIDEO_BITRATE_KBPS}k",
            "-maxrate",
            f"{PUBLISH_VIDEO_MAXRATE_KBPS}k",
            "-bufsize",
            f"{PUBLISH_VIDEO_MAXRATE_KBPS * 2}k",
        ]
    if encoder == "h264_qsv":
        return [
            "-c:v",
            "h264_qsv",
            "-preset",
            "medium",
            "-global_quality",
            "27",
            "-b:v",
            f"{PUBLISH_VIDEO_BITRATE_KBPS}k",
            "-maxrate",
            f"{PUBLISH_VIDEO_MAXRATE_KBPS}k",
        ]
    return [
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "25",
        "-maxrate",
        f"{PUBLISH_VIDEO_MAXRATE_KBPS}k",
        "-bufsize",
        f"{PUBLISH_VIDEO_MAXRATE_KBPS * 2}k",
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
    }


def cmd_audio(tc: Toolchain, args: argparse.Namespace) -> dict[str, Any]:
    timeout_sec = resolve_timeout(args, 300)
    src = Path(args.input).resolve()
    info = probe_media(tc, src, timeout=min(timeout_sec or 30, 30))
    snapshot = capture_snapshot(src)
    if not info.has_audio:
        raise ToolError("ffmpeg_error", f"No audio stream found in {src}", path=str(src))

    speed = float(args.speed)
    if speed <= 0:
        raise ToolError("invalid_args", "--speed must be positive")

    chunk_minutes = float(args.chunk_minutes)
    if chunk_minutes < 0:
        raise ToolError("invalid_args", "--chunk-minutes must be >= 0")

    if args.output_dir:
        out_dir = Path(args.output_dir).resolve()
        out_dir.mkdir(parents=True, exist_ok=True)
    else:
        out_dir = Path(tempfile.mkdtemp(prefix="avr_audio_"))

    ext = ".mp3" if args.format == "mp3" else ".m4a"
    codec = "libmp3lame" if args.format == "mp3" else "aac"

    total_src_sec = info.duration or info.audio_duration
    max_cap_src = MAX_AUDIO_CHUNK_SECONDS * speed
    chunk_src_sec = (
        min(chunk_minutes * 60.0, MAX_AUDIO_CHUNK_SECONDS) * speed
        if chunk_minutes > 0
        else max_cap_src
    )
    tail_merge_sec = min(60.0, chunk_src_sec * 0.25)
    segments: list[tuple[Optional[float], Optional[float]]] = []
    if total_src_sec is not None and total_src_sec > chunk_src_sec:
        pos = 0.0
        while pos < total_src_sec - 0.5:
            remaining = total_src_sec - pos
            if remaining <= chunk_src_sec:
                segments.append((pos, remaining))
                break
            tail = remaining - chunk_src_sec
            if tail < tail_merge_sec and remaining <= max_cap_src:
                segments.append((pos, remaining))
                break
            segments.append((pos, chunk_src_sec))
            pos += chunk_src_sec
    else:
        segments.append((None, total_src_sec))

    filter_parts = ["aresample=async=1:first_pts=0"]
    tempo = build_atempo_chain(speed)
    if tempo:
        filter_parts.append(tempo)
    filter_parts.append("loudnorm=I=-16:TP=-1.5:LRA=11")
    af = ",".join(filter_parts)

    results: list[dict[str, Any]] = []
    multi = len(segments) > 1
    safe_stem = re.sub(r'[<>:"/\\|?*]+', "_", src.stem).strip()[:80] or "audio"

    for idx, (start_s, seg_src_len) in enumerate(segments, start=1):
        suffix = f"_part{idx:02d}" if multi else ""
        final_path = out_dir / f"{safe_stem}{suffix}{ext}"
        temp_path = make_temp_sibling(final_path)
        cmd = [tc.ffmpeg, "-y", "-nostdin", "-hide_banner", "-loglevel", "error", "-xerror"]
        if start_s is not None:
            cmd.extend(["-ss", f"{start_s:.3f}"])
        if start_s is not None and seg_src_len is not None:
            cmd.extend(["-t", f"{seg_src_len:.3f}"])
        cmd.extend(
            [
                "-i",
                str(src),
                "-map",
                "0:a:0",
                "-vn",
                "-filter:a",
                af,
                "-ac",
                "1",
                "-ar",
                DEFAULT_AUDIO_SAMPLE_RATE,
                "-c:a",
                codec,
                "-b:a",
                args.bitrate,
            ]
        )
        if ext == ".m4a":
            cmd.extend(["-movflags", "+faststart"])
        cmd.append(str(temp_path))

        try:
            rc, _, err = run_cmd(cmd, timeout=timeout_sec)
            if rc != 0:
                raise ToolError("ffmpeg_error", f"FFmpeg audio extraction failed: {err.strip()}")
            ensure_input_unchanged(src, snapshot)
            exp_dur = (seg_src_len / speed) if seg_src_len is not None else None
            out_info = validate_media_output(
                tc, temp_path, require_video=False, require_audio=True, expected_duration=exp_dur
            )
            committed = safe_commit(temp_path, final_path, no_overwrite=False)
            s_start = round(start_s or 0.0, 2)
            seg_actual_src = (
                out_info.duration * speed
                if out_info.duration is not None
                else (seg_src_len if seg_src_len is not None else 0.0)
            )
            s_end = round(s_start + seg_actual_src, 2)
            force_h = (total_src_sec or s_end) >= 3600
            results.append(
                {
                    "path": str(committed),
                    "size_mb": round(committed.stat().st_size / (1024 * 1024), 2),
                    "duration_sec": round(out_info.duration, 2) if out_info.duration is not None else None,
                    "duration_hms": format_hms(out_info.duration),
                    "source_start_sec": s_start,
                    "source_start_hms": format_hms(s_start, force_hours=force_h),
                    "source_end_sec": s_end,
                    "source_end_hms": format_hms(s_end, force_hours=force_h),
                }
            )
        except Exception:
            if temp_path.exists():
                temp_path.unlink(missing_ok=True)
            raise

    return {
        "ok": True,
        "input": str(src),
        "speed": speed,
        "chunk_minutes": chunk_minutes,
        "output_dir": str(out_dir),
        "files": results,
    }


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
                    "sec": round(sec, 2),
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
    except Exception:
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
        end_s = min(end_s, max(0.0, info.duration - 0.1))
        start_s = min(start_s, end_s)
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
    end_s = (
        parse_timestamp(args.end)
        if args.end is not None
        else (info.duration if info.duration is not None else start_s)
    )
    if info.duration is not None:
        end_s = min(end_s, max(0.0, info.duration - 0.1))
        start_s = min(start_s, end_s)
    if end_s < start_s:
        raise ToolError("invalid_args", "--end must be >= --start")

    span = max(0.0, end_s - start_s)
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

    subsampled = False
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
                "sec": round(sec, 2),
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
    if width > 0:
        cmd.extend(["-vf", f"scale={width}:-2:flags=lanczos"])
    cmd.extend(["-q:v", "2", str(temp_out)])

    try:
        rc, _, err = run_cmd(cmd, timeout=timeout_sec)
        if rc != 0 or not temp_out.is_file() or temp_out.stat().st_size == 0:
            raise ToolError("ffmpeg_error", f"FFmpeg frame extraction failed: {err.strip()}")
        out_info = probe_media(tc, temp_out, timeout=min(timeout_sec, 30))
        committed = safe_commit(temp_out, final_path, no_overwrite=False)
        return {
            "output": str(committed),
            "size_kb": round(committed.stat().st_size / 1024, 1),
            "at_sec": round(at_s, 2),
            "at_hms": format_hms(at_s, force_hours=force_hours),
            "width": out_info.width,
            "height": out_info.height,
        }
    except Exception:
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

    timestamps: list[float] = []
    for raw_at in raw_ats:
        at_s = parse_timestamp(raw_at)
        if info.duration is not None:
            at_s = min(at_s, max(0.0, info.duration - 0.1))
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
            final_path = out_dir / f"frame_{int(round(at_s))}s.jpg"
        else:
            tmp_dir = Path(tempfile.mkdtemp(prefix="avr_frame_"))
            final_path = tmp_dir / f"frame_{int(round(at_s))}s.jpg"

        meta = _extract_single_frame(
            tc, src, at_s, width, final_path, force_hours, timeout_sec
        )
        return {"ok": True, "input": str(src), **meta}

    if args.output_dir:
        out_dir = Path(args.output_dir).resolve()
        out_dir.mkdir(parents=True, exist_ok=True)
    else:
        out_dir = Path(tempfile.mkdtemp(prefix="avr_frames_"))

    files: list[dict[str, Any]] = []
    for idx, at_s in enumerate(timestamps, start=1):
        final_path = out_dir / f"frame_{idx:02d}_{int(round(at_s))}s.jpg"
        meta = _extract_single_frame(
            tc, src, at_s, width, final_path, force_hours, timeout_sec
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
        "0:a:0",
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

    if intervals and (
        intervals[-1][1] is None or abs(intervals[-1][1] - duration) <= 0.35
    ):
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
        cmd.extend(["-map", "0:a:0?"])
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
        stderr_text = proc.stderr.read()
        rc = proc.wait()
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
    except Exception:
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

    final_path = Path(args.output).resolve()
    if final_path.suffix.lower() != ".mp4":
        final_path = final_path.with_suffix(".mp4")
    final_path.parent.mkdir(parents=True, exist_ok=True)

    max_height = int(args.max_height)
    fps = int(args.fps)
    if max_height < 120 or fps < 1:
        raise ToolError("invalid_args", "--max-height must be >= 120 and --fps must be >= 1")

    use_loudnorm = not bool(args.no_loudnorm)
    trim_info: dict[str, Any] = {"enabled": bool(args.trim_silence), "trimmed": False}
    trim_start: Optional[float] = None
    trim_duration: Optional[float] = None
    expected_duration = info.duration

    if args.trim_silence:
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
            )
            if trim_info.get("trimmed"):
                trim_start = float(trim_info["trim_start_sec"])
                trim_duration = float(trim_info["trim_duration_sec"])
                expected_duration = trim_duration

    encoder = detect_video_encoder(tc)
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
        )
        return run_ffmpeg_with_progress(
            cmd, expected_duration, enc, src.name, timeout=timeout_sec
        )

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
        committed = safe_commit(temp_out, final_path, no_overwrite=bool(args.no_overwrite))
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
            "input_size_mb": round(info.size_bytes / (1024 * 1024), 2),
            "output_size_mb": out_mb,
            "duration_sec": round(out_info.duration, 2) if out_info.duration is not None else None,
            "duration_hms": format_hms(out_info.duration),
            "width": out_info.width,
            "height": out_info.height,
            "fps": out_info.fps,
        }
    except Exception:
        if temp_out.exists():
            temp_out.unlink(missing_ok=True)
        raise


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="video_tool.py",
        description="Native FFmpeg helper for agentic video review and optional MP4 publishing.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_probe = sub.add_parser("probe", help="Inspect video/audio metadata as JSON.")
    p_probe.add_argument("input", help="Path to input video/audio file.")
    p_probe.add_argument("--timeout", type=int, default=0, help="FFmpeg/ffprobe timeout in seconds (0 = default).")

    p_audio = sub.add_parser("audio", help="Extract normalized mono audio for fast review.")
    p_audio.add_argument("input", help="Path to input media file.")
    p_audio.add_argument("--output-dir", default=None, help="Output directory (default: Temp).")
    p_audio.add_argument("--speed", type=float, default=DEFAULT_AUDIO_SPEED, help="Audio speed (default: 1.0).")
    p_audio.add_argument("--bitrate", default=DEFAULT_AUDIO_BITRATE, help="Audio bitrate (default: 48k).")
    p_audio.add_argument("--format", choices=["mp3", "m4a"], default="mp3", help="Output audio format.")
    p_audio.add_argument(
        "--chunk-minutes",
        type=float,
        default=DEFAULT_AUDIO_CHUNK_MINUTES,
        help="Split audio into chunks of N minutes for lossless transcription (default: 20; 0 = 4-hour safety cap only).",
    )
    p_audio.add_argument("--timeout", type=int, default=0, help="FFmpeg timeout in seconds (0 = default).")

    p_grid = sub.add_parser("grid", help="Build a contact sheet with burned timecodes.")
    p_grid.add_argument("input", help="Path to input video file.")
    p_grid.add_argument("--start", required=True, help="Start timestamp (sec, MM:SS, or HH:MM:SS).")
    p_grid.add_argument("--end", required=True, help="End timestamp (sec, MM:SS, or HH:MM:SS).")
    p_grid.add_argument("--cols", type=int, default=3, help="Grid columns (default: 3).")
    p_grid.add_argument("--rows", type=int, default=3, help="Grid rows (default: 3).")
    p_grid.add_argument("--tile-width", type=int, default=480, help="Width per tile in px (default: 480).")
    p_grid.add_argument("--output", default=None, help="Output JPEG path (default: Temp).")
    p_grid.add_argument("--timeout", type=int, default=0, help="FFmpeg timeout in seconds (0 = default).")

    p_scenes = sub.add_parser("scenes", help="Detect scene/slide changes and build a contact sheet.")
    p_scenes.add_argument("input", help="Path to input video file.")
    p_scenes.add_argument("--start", default="0", help="Start timestamp (default: 0).")
    p_scenes.add_argument("--end", default=None, help="End timestamp (default: full duration).")
    p_scenes.add_argument("--threshold", type=float, default=10.0, help="FFmpeg scdet threshold (default: 10.0).")
    p_scenes.add_argument("--min-gap", type=float, default=2.0, help="Min seconds between kept scene cuts (default: 2.0).")
    p_scenes.add_argument("--max-frames", type=int, default=24, help="Max frames before uniform subsampling (default: 24).")
    p_scenes.add_argument(
        "--strategy",
        choices=["auto", "scdet", "interval"],
        default="auto",
        help="Scene selection strategy (default: auto).",
    )
    p_scenes.add_argument("--cols", type=int, default=4, help="Contact sheet columns (default: 4).")
    p_scenes.add_argument("--tile-width", type=int, default=480, help="Width per tile in px (default: 480).")
    p_scenes.add_argument("--output", default=None, help="Output contact sheet JPEG path (default: Temp).")
    p_scenes.add_argument("--no-sheet", action="store_true", help="Return scene timestamps JSON only without building JPEG.")
    p_scenes.add_argument("--timeout", type=int, default=0, help="FFmpeg timeout in seconds (0 = default).")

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
    p_frame.add_argument("--output", default=None, help="Output JPEG path for single frame (default: Temp).")
    p_frame.add_argument("--output-dir", default=None, help="Output directory for batch frames (default: Temp).")
    p_frame.add_argument("--timeout", type=int, default=0, help="FFmpeg timeout in seconds (0 = default).")

    p_pub = sub.add_parser("publish", help="Transcode any video to MP4 (720p, 30 fps, 1.0x, faststart).")
    p_pub.add_argument("input", help="Path to input video file.")
    p_pub.add_argument("--output", required=True, help="Destination MP4 file path.")
    p_pub.add_argument("--max-height", type=int, default=PUBLISH_MAX_HEIGHT, help="Max height (default: 720).")
    p_pub.add_argument("--fps", type=int, default=PUBLISH_FPS, help="Target FPS (default: 30).")
    p_pub.add_argument("--no-overwrite", action="store_true", help="Append suffix instead of overwriting.")
    p_pub.add_argument("--trim-silence", action="store_true", help="Trim leading and trailing silence only.")
    p_pub.add_argument("--silence-db", type=float, default=-35.0, help="Silence threshold in dB (default: -35.0).")
    p_pub.add_argument("--silence-min", type=float, default=0.4, help="Min edge silence duration in sec (default: 0.4).")
    p_pub.add_argument("--silence-pad", type=float, default=0.25, help="Padding to preserve around speech edges (default: 0.25).")
    p_pub.add_argument("--no-loudnorm", action="store_true", help="Disable EBU R128 loudnorm audio normalization.")
    p_pub.add_argument("--timeout", type=int, default=0, help="FFmpeg timeout in seconds (0 = no publish timeout).")

    return parser


def main(argv: list[str]) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        tc = resolve_toolchain()
        handlers = {
            "probe": cmd_probe,
            "audio": cmd_audio,
            "grid": cmd_grid,
            "scenes": cmd_scenes,
            "frame": cmd_frame,
            "publish": cmd_publish,
        }
        payload = handlers[args.command](tc, args)
        print(json.dumps(payload, ensure_ascii=False, indent=2))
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
    except ValueError as exc:
        err_payload = {"ok": False, "kind": "invalid_args", "error": str(exc)}
        print(json.dumps(err_payload, ensure_ascii=False), file=sys.stderr)
        return 1
    except Exception as exc:
        err_payload = {"ok": False, "kind": "unexpected_error", "error": str(exc)}
        print(json.dumps(err_payload, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
