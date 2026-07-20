"""Sliding-window frame dedup via downsampled pixel difference."""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image

_SAMPLE_SIZE = (64, 36)
_DIFF_THRESHOLD = 4.0  # mean abs diff on 0-255 scale; below => duplicate
_WINDOW = 3  # compare against the last N kept frames


def _fingerprint(path: Path) -> np.ndarray:
    with Image.open(path) as im:
        im = im.convert("RGB").resize(_SAMPLE_SIZE)
        return np.asarray(im, dtype=np.int16)


def dedupe_frames(frames: list[dict], frames_dir: str | Path,
                  threshold: float = _DIFF_THRESHOLD, window: int = _WINDOW) -> list[dict]:
    """Drop frames that are near-identical to any of the last `window` kept frames."""
    base = Path(frames_dir)
    kept: list[dict] = []
    prints: list[np.ndarray] = []
    for frame in frames:
        fp = _fingerprint(base / frame["file"])
        dup = False
        for prev in prints[-window:]:
            if np.abs(fp - prev).mean() < threshold:
                dup = True
                break
        if dup:
            (base / frame["file"]).unlink(missing_ok=True)
            continue
        frame = dict(frame)
        frame["selection_reason"] = frame.get("selection_reason", "scene_or_floor")
        kept.append(frame)
        prints.append(fp)
    return kept
