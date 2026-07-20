"""Frame extraction: single-pass ffmpeg scene detection + density floor."""

from __future__ import annotations

import re
import shutil
from pathlib import Path

from .ffmpeg_utils import run_ffmpeg

_PTS_RE = re.compile(r"pts_time:([0-9.]+)")


def extract_frames(video_path: str, out_dir: str | Path, scene_threshold: float = 0.3,
                   width: int = 768, floor_sec: float = 1.0) -> list[dict]:
    """Extract scene-change frames in a single ffmpeg pass.

    Filter: select frames where the scene score exceeds `scene_threshold`, OR
    the first frame, OR at least one frame every `floor_sec` seconds
    (`gte(t-prev_selected_t, floor)`). Timestamps are recovered from showinfo.

    Returns [{file, timestamp_sec, selection_reason}] sorted by time.
    """
    out = Path(out_dir)
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)

    select = (
        f"select='gt(scene,{scene_threshold})"
        f"+eq(n,0)+gte(t-prev_selected_t,{floor_sec})'"
    )
    vf = f"{select},scale={width}:-2,showinfo"
    proc = run_ffmpeg([
        "-i", str(video_path),
        "-vf", vf,
        "-fps_mode", "vfr",
        "-q:v", "3",
        str(out / "%05d.jpg"),
    ])
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg frame extraction failed: {proc.stderr[-2000:]}")

    timestamps = [float(m) for m in _PTS_RE.findall(proc.stderr)]
    files = sorted(out.glob("*.jpg"))
    frames = []
    for f, ts in zip(files, timestamps, strict=False):
        frames.append({
            "file": f.name,
            "timestamp_sec": round(ts, 3),
            "selection_reason": "scene_or_floor",
        })
    return frames


def extract_at(video_path: str, timestamps: list[float], out_dir: str | Path,
               width: int = 768) -> list[dict]:
    """Extract one frame at each requested timestamp (for get_frames_at)."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    results = []
    for i, ts in enumerate(timestamps):
        name = f"at_{i:03d}_{ts:.2f}s.jpg"
        proc = run_ffmpeg([
            "-ss", f"{max(ts, 0):.3f}",
            "-i", str(video_path),
            "-frames:v", "1",
            "-vf", f"scale={width}:-2",
            "-q:v", "3",
            "-y", str(out / name),
        ])
        if proc.returncode == 0 and (out / name).exists():
            results.append({
                "file": name,
                "timestamp_sec": round(ts, 3),
                "selection_reason": "on_demand",
            })
    return results
