"""Content-hash based cache for analysis results."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

_CHUNK = 1 << 20  # 1 MiB
_HEAD_TAIL = 8 << 20  # hash first + last 8 MiB plus size for speed on large files


def default_cache_root() -> Path:
    env = os.environ.get("LLM_VIDEO_MCP_CACHE")
    if env:
        return Path(env)
    return Path.home() / ".cache" / "llm-video-mcp"


def content_hash(video_path: str) -> str:
    """Stable hash of video content (head + tail + size; fast for big files)."""
    size = os.path.getsize(video_path)
    h = hashlib.sha256()
    h.update(str(size).encode())
    with open(video_path, "rb") as f:
        if size <= 2 * _HEAD_TAIL:
            while chunk := f.read(_CHUNK):
                h.update(chunk)
        else:
            h.update(f.read(_HEAD_TAIL))
            f.seek(size - _HEAD_TAIL)
            h.update(f.read(_HEAD_TAIL))
    return h.hexdigest()[:16]


def cache_dir_for(video_path: str, root: Path | None = None) -> Path:
    root = root or default_cache_root()
    d = root / content_hash(video_path)
    d.mkdir(parents=True, exist_ok=True)
    return d
