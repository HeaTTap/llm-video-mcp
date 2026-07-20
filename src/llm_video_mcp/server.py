"""MCP server (stdio) exposing analyze_video / get_frames_at / get_transcript."""

from __future__ import annotations

import base64
from pathlib import Path

from mcp.server.fastmcp import FastMCP
from mcp.types import ImageContent

from .pipeline import analyze, frames_at

mcp = FastMCP("llm-video-mcp")


@mcp.tool()
def analyze_video(path_or_url: str, token_budget: int = 32000, model: str = "default",
                  lang: str | None = None, cookies: str | None = None) -> dict:
    """Analyze a video (local path or URL) within a token budget.

    Returns scene-aware frames (as on-disk paths), a transcript and a timeline
    (shot table with static/pan/zoom labels). The token budget reverse-derives
    frame count, resolution, contact-sheet packing and transcript truncation.
    Results are cached by video content hash; repeated calls return instantly.
    """
    return analyze(path_or_url, token_budget=token_budget, model=model, lang=lang,
                   cookies=cookies)


@mcp.tool()
def get_frames_at(path_or_url: str, timestamp: float, window: float = 5.0,
                  count: int = 3, as_images: bool = False) -> dict:
    """Get frames near a specific timestamp for incremental, on-demand viewing.

    Returns frame file paths by default; set as_images=true to also embed the
    frames as MCP image content (costs image tokens — mind your budget).
    """
    result = frames_at(path_or_url, timestamp, window=window, count=count)
    if as_images:
        images = []
        for f in result["frames"]:
            data = Path(result["frames_dir"], f["file"]).read_bytes()
            images.append(ImageContent(type="image", data=base64.b64encode(data).decode(),
                                       mimeType="image/jpeg").model_dump())
        result["images"] = images
    return result


@mcp.tool()
def get_transcript(path_or_url: str, start: float | None = None, end: float | None = None,
                   lang: str | None = None, cookies: str | None = None) -> dict:
    """Get only the transcript (text + timestamped segments), no frames.

    Prefers embedded/sidecar subtitles; falls back to faster-whisper with VAD
    gating (silent videos honestly report no_speech instead of hallucinating).
    """
    result = analyze(path_or_url, token_budget=1_000_000, lang=lang, cookies=cookies)
    segments = result["transcript"]["segments"]
    if start is not None:
        segments = [s for s in segments if s["end"] >= start]
    if end is not None:
        segments = [s for s in segments if s["start"] <= end]
    return {
        "text": " ".join(s["text"] for s in segments),
        "segments": segments,
        "source": result["transcript"]["source"],
        "language": result["transcript"]["language"],
        "no_speech": result["transcript"]["no_speech"],
    }


def run() -> None:
    mcp.run(transport="stdio")
