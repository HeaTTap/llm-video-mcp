"""Timeline layer: shot table, cuts/min, simple static/pan/zoom motion labels."""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image

_SAMPLE = (64, 36)
_STATIC_DIFF = 3.0  # mean abs diff below this => static shot


def _gray(path: Path) -> np.ndarray:
    with Image.open(path) as im:
        im = im.convert("L").resize(_SAMPLE)
        return np.asarray(im, dtype=np.float32)


def _best_shift(a: np.ndarray, b: np.ndarray, max_shift: int = 6) -> tuple[int, int, float]:
    """Shift (dy, dx) of b that minimizes mean abs diff vs a, plus that diff."""
    best = (0, 0, float(np.abs(a - b).mean()))
    for dy in range(-max_shift, max_shift + 1, 2):
        for dx in range(-max_shift, max_shift + 1, 2):
            if dy == 0 and dx == 0:
                continue
            shifted = np.roll(np.roll(b, dy, axis=0), dx, axis=1)
            d = float(np.abs(a - shifted).mean())
            if d < best[2]:
                best = (dy, dx, d)
    return best


def _zoom_gain(a: np.ndarray, b: np.ndarray) -> float:
    """How much comparing b's center-crop (zoomed-out view) lowers the diff."""
    h, w = a.shape
    crop = b[h // 8: h - h // 8, w // 8: w - w // 8]
    zoomed = np.asarray(
        Image.fromarray(crop.astype(np.uint8)).resize((w, h)), dtype=np.float32
    )
    return float(np.abs(a - b).mean()) - float(np.abs(a - zoomed).mean())


def _classify_motion(shot_frames: list[Path]) -> str:
    if len(shot_frames) < 2:
        return "static"
    a, b = _gray(shot_frames[0]), _gray(shot_frames[-1])
    base = float(np.abs(a - b).mean())
    if base < _STATIC_DIFF:
        return "static"
    dy, dx, shift_diff = _best_shift(a, b)
    if shift_diff < base * 0.6 and (abs(dx) >= 2 or abs(dy) >= 2):
        return "pan"
    if _zoom_gain(a, b) > base * 0.2:
        return "zoom"
    return "static"


def build_timeline(frames: list[dict], frames_dir: str | Path, duration_sec: float) -> dict:
    """Build shots from scene-cut frames (consecutive selected frames = cut points).

    Scene-selected frames mark shot boundaries; the floor frames inside a shot
    are used for motion classification.
    """
    base = Path(frames_dir)
    if not frames:
        return {"duration_sec": round(duration_sec, 3), "cuts_per_min": 0.0, "shots": []}

    times = [f["timestamp_sec"] for f in frames]
    boundaries = [0.0] + times + [duration_sec]
    shots = []
    for i in range(len(times)):
        start = times[i]
        end = times[i + 1] if i + 1 < len(times) else duration_sec
        # frames within this shot span (including boundary frame itself)
        members = [base / f["file"] for f in frames if start <= f["timestamp_sec"] <= end]
        shots.append({
            "shot_id": i,
            "start_sec": round(start, 3),
            "end_sec": round(end, 3),
            "duration_sec": round(end - start, 3),
            "motion": _classify_motion(members[:4]) if members else "static",
        })

    # drop zero-length trailing shot
    shots = [s for s in shots if s["duration_sec"] > 0.05]
    for i, s in enumerate(shots):
        s["shot_id"] = i

    cuts = max(len(shots) - 1, 0)
    cuts_per_min = round(cuts / (duration_sec / 60.0), 2) if duration_sec > 0 else 0.0
    return {
        "duration_sec": round(duration_sec, 3),
        "cuts_per_min": cuts_per_min,
        "shot_count": len(shots),
        "shots": shots,
        "_boundaries": boundaries,  # internal, stripped before output
    }
