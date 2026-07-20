"""ffmpeg/ffprobe subprocess helpers."""

from __future__ import annotations

import json
import shutil
import subprocess


class FFmpegNotFoundError(RuntimeError):
    pass


def _find(binary: str) -> str:
    path = shutil.which(binary)
    if not path:
        raise FFmpegNotFoundError(
            f"{binary} not found on PATH. Install ffmpeg: "
            "`winget install ffmpeg` (Windows) / `brew install ffmpeg` (macOS) / "
            "`sudo apt install ffmpeg` (Debian/Ubuntu)."
        )
    return path


def ffmpeg_path() -> str:
    return _find("ffmpeg")


def ffprobe_path() -> str:
    return _find("ffprobe")


def run_ffmpeg(args: list[str], capture: bool = True) -> subprocess.CompletedProcess:
    cmd = [ffmpeg_path(), "-hide_banner", *args]
    return subprocess.run(cmd, capture_output=capture, text=True, check=False)


def probe_duration(video_path: str) -> float:
    out = subprocess.run(
        [ffprobe_path(), "-v", "error", "-show_entries", "format=duration",
         "-of", "json", video_path],
        capture_output=True, text=True, check=False,
    )
    if out.returncode != 0:
        raise RuntimeError(f"ffprobe failed for {video_path}: {out.stderr.strip()}")
    return float(json.loads(out.stdout)["format"]["duration"])


def has_subtitle_stream(video_path: str) -> bool:
    out = subprocess.run(
        [ffprobe_path(), "-v", "error", "-select_streams", "s",
         "-show_entries", "stream=index", "-of", "csv=p=0", video_path],
        capture_output=True, text=True, check=False,
    )
    return bool(out.stdout.strip())
