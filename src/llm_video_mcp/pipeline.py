"""End-to-end analysis pipeline with content-hash caching."""

from __future__ import annotations

import json
import math
from pathlib import Path

from PIL import Image

from .budget import BudgetPlan, plan
from .cache import cache_dir_for
from .deduper import dedupe_frames
from .extractor import extract_at, extract_frames
from .fetcher import fetch
from .ffmpeg_utils import probe_duration
from .timeline import build_timeline
from .transcriber import transcribe


def _pack_contact_sheets(frames: list[dict], frames_dir: Path, grid: int,
                         width: int) -> list[dict]:
    """Pack frames into contact-sheet images (`grid` frames per sheet)."""
    if grid <= 1 or not frames:
        return frames
    cols = int(math.sqrt(grid))
    cell_w = width // cols
    sheets = []
    for s in range(0, len(frames), grid):
        chunk = frames[s:s + grid]
        imgs = [Image.open(frames_dir / f["file"]) for f in chunk]
        cell_h = max(im.height * cell_w // im.width for im in imgs)
        sheet = Image.new("RGB", (cols * cell_w, cols * cell_h), (0, 0, 0))
        for i, im in enumerate(imgs):
            im = im.resize((cell_w, cell_h))
            sheet.paste(im, ((i % cols) * cell_w, (i // cols) * cell_h))
        name = f"sheet_{s // grid:04d}.jpg"
        sheet.save(frames_dir / name, quality=85)
        for im in imgs:
            im.close()
        sheets.append({
            "file": name,
            "timestamp_sec": chunk[0]["timestamp_sec"],
            "selection_reason": f"contact_sheet_{cols}x{cols}",
            "covers": [{"timestamp_sec": f["timestamp_sec"], "file": f["file"]} for f in chunk],
        })
    return sheets


def analyze(source: str, token_budget: int = 32000, model: str = "default",
            lang: str | None = None, whisper_model: str = "base",
            cookies: str | None = None, do_transcribe: bool = True,
            whisper_fn=None, cache_root: Path | None = None,
            model_config: dict | None = None) -> dict:
    """Analyze a video (local path or URL) under a token budget.

    Returns a result dict with budget plan, frames, transcript and timeline;
    artifacts are persisted under the content-hash cache dir. Repeated calls
    for the same video content hit the cache when the plan matches.
    """
    video_path = fetch(source, cookies=cookies)
    duration = probe_duration(str(video_path))
    bp: BudgetPlan = plan(token_budget, duration_sec=duration, model=model,
                          model_config=model_config)

    work = cache_dir_for(str(video_path), root=cache_root)
    frames_dir = work / "frames"
    result_path = work / "result.json"

    # Everything that changes the output must be part of the cache key: the
    # full budget plan (token_budget, model, grid, ...) plus the transcription
    # knobs. whisper_model/lang are irrelevant when transcription is off, so
    # they are normalized away to avoid spurious misses.
    cache_key = {
        "plan": bp.to_dict(),
        "do_transcribe": do_transcribe,
        "whisper_model": whisper_model if do_transcribe else None,
        "lang": lang if do_transcribe else None,
    }

    if result_path.exists():
        cached = json.loads(result_path.read_text(encoding="utf-8"))
        if cached.get("cache_key") == cache_key:
            cached["cache_hit"] = True
            return cached

    raw_frames = extract_frames(str(video_path), frames_dir,
                                scene_threshold=bp.scene_threshold,
                                width=bp.frame_width)
    frames = dedupe_frames(raw_frames, frames_dir)

    # Enforce the budget's frame cap by dropping the least informative tail
    # (evenly subsample to keep coverage across the whole video).
    if len(frames) > bp.max_frames:
        step = len(frames) / bp.max_frames
        keep_idx = {int(i * step) for i in range(bp.max_frames)}
        frames = [f for i, f in enumerate(frames) if i in keep_idx]
        live = {f["file"] for f in frames}
        for jpg in frames_dir.glob("*.jpg"):
            if jpg.name not in live:
                jpg.unlink(missing_ok=True)

    packed = _pack_contact_sheets(frames, frames_dir, bp.grid, bp.frame_width)

    if do_transcribe:
        tr = transcribe(str(video_path), model_size=whisper_model, lang=lang,
                        whisper_fn=whisper_fn)
    else:
        tr = {"segments": [], "source": "disabled", "language": lang, "no_speech": True}
    full_text = " ".join(s["text"] for s in tr["segments"])
    if len(full_text) > bp.transcript_max_chars:
        full_text = full_text[:bp.transcript_max_chars] + "…[truncated]"

    timeline = build_timeline(frames, frames_dir, duration)
    timeline.pop("_boundaries", None)

    result = {
        "source": source,
        "video_path": str(video_path),
        "cache_dir": str(work),
        "duration_sec": round(duration, 3),
        "plan": bp.to_dict(),
        "cache_key": cache_key,
        "frames": packed,
        "frames_dir": str(frames_dir),
        "frame_count": len(packed),
        "transcript": {
            "text": full_text,
            "segments": tr["segments"],
            "source": tr["source"],
            "language": tr.get("language"),
            "no_speech": tr["no_speech"],
        },
        "timeline": timeline,
        "estimated_tokens": bp.estimated_tokens,
        "cache_hit": False,
    }

    (work / "frames.json").write_text(
        json.dumps(packed, ensure_ascii=False, indent=2), encoding="utf-8")
    (work / "transcript.json").write_text(
        json.dumps(result["transcript"], ensure_ascii=False, indent=2), encoding="utf-8")
    (work / "timeline.json").write_text(
        json.dumps(timeline, ensure_ascii=False, indent=2), encoding="utf-8")
    result_path.write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result


def frames_at(source: str, timestamp: float, window: float = 5.0, count: int = 3,
              cookies: str | None = None, cache_root: Path | None = None,
              width: int = 768) -> dict:
    """Extract `count` frames evenly spaced around `timestamp` (±window)."""
    video_path = fetch(source, cookies=cookies)
    duration = probe_duration(str(video_path))
    t0 = max(0.0, timestamp - window)
    t1 = min(duration, timestamp + window)
    count = max(1, count)
    if count == 1:
        stamps = [(t0 + t1) / 2]
    else:
        stamps = [t0 + (t1 - t0) * i / (count - 1) for i in range(count)]

    work = cache_dir_for(str(video_path), root=cache_root) / "ondemand"
    frames = extract_at(str(video_path), stamps, work, width=width)
    return {
        "video_path": str(video_path),
        "frames_dir": str(work),
        "frames": frames,
    }
