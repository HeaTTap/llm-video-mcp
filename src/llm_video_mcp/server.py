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
    """Analyze a video end-to-end within a token budget: frames + transcript + shot timeline.

    Use this FIRST for any "understand / summarize / what happens in this video"
    request — one pass returns everything: frame file paths (open them with your
    image/file-reading tool), a transcript, and a shot timeline with timestamps.
    For follow-up "show me moment X" questions call get_frames_at instead of
    re-running this; for text-only questions call get_transcript (cheaper).

    Args:
        path_or_url: Local video path (any container/codec ffmpeg can read) or a
            video URL. Bilibili/腾讯视频/优酷/微博 work directly; YouTube needs
            https_proxy set; 抖音/西瓜 need cookies from `llm-video-mcp bootstrap-cookies`.
        token_budget: Maximum estimated tokens the result may occupy (default 32000).
            Frame count, resolution, contact-sheet packing and transcript length are
            reverse-derived from this budget; the estimate is guaranteed <= budget.
        model: Frame token-pricing profile: "default" | "claude" | "gpt" | "gemini"
            | "kimi". Pick the host agent's family when known.
        lang: Transcription language code (e.g. "zh", "en"); None = auto-detect.
        cookies: Optional path to a cookies.txt for platforms that require it.

    Behavior and cost: remote videos are downloaded via yt-dlp; artifacts are
    written to ~/.cache/llm-video-mcp/<content-hash>/ (frames/*.jpg,
    transcript.json, timeline.json). Results are cached by video content hash, so
    repeat calls on the same video return instantly. The first transcription
    downloads a faster-whisper model once (cached afterwards). CPU reference: a
    5-minute video at budget 8000 finishes in ~40-60 s.

    Returns: dict with plan (derived parameters + estimated_tokens), frame_count,
    frames_dir, transcript (text, segments, source, language, no_speech) and
    timeline (shots with start/end/motion). Silent videos set no_speech=true
    instead of hallucinating text. Raises on unreachable URLs, unsupported
    platforms, or missing ffmpeg.
    """
    return analyze(path_or_url, token_budget=token_budget, model=model, lang=lang,
                   cookies=cookies)


@mcp.tool()
def get_frames_at(path_or_url: str, timestamp: float, window: float = 5.0,
                  count: int = 3, as_images: bool = False) -> dict:
    """Get frames around one specific moment, for incremental follow-up viewing.

    Use this AFTER analyze_video when asked about a particular moment ("what is
    on screen at 2:00?") instead of re-analyzing the whole video. Not for
    first-pass understanding (use analyze_video) or text-only questions
    (use get_transcript).

    Args:
        path_or_url: Local video path or URL, same sources as analyze_video.
        timestamp: Center moment in SECONDS (e.g. 120.0 for 2:00).
        window: Half-width of the covered span in seconds (default 5.0 → frames
            cover timestamp ±5 s, clamped to the video duration).
        count: Number of frames to extract, evenly spaced across the span
            (default 3).
        as_images: False (default) returns frame file paths only; True also
            embeds the frames as MCP image content so you can see them
            immediately — this spends image tokens, so enable only within budget.

    Returns: dict with video_path, frames_dir and frames (frame file paths).
    Extraction results are cached under the video's content-hash directory.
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
    """Get only the spoken-text transcript of a video (text + timestamped segments).

    Cheapest of the three tools — no frame extraction. Use it for text-only
    questions: "what does the speaker say about X?", quotes, subtitles. For
    visual questions use analyze_video or get_frames_at.

    Args:
        path_or_url: Local video path or URL, same sources as analyze_video.
        start: Keep only segments ending at/after this time in SECONDS;
            None = from the beginning.
        end: Keep only segments starting at/before this time in SECONDS;
            None = to the end.
        lang: Transcription language code (e.g. "zh", "en"); None = auto-detect.
        cookies: Optional path to a cookies.txt for platforms that require it.

    Behavior: prefers sidecar/embedded subtitles when present; otherwise
    transcribes with faster-whisper (VAD-gated, model downloaded once on first
    use). Results are cached by video content hash.

    Returns: dict with text (full joined transcript), segments (start/end/text
    per line), source ("sidecar_subtitle" | "embedded_subtitle" |
    "faster-whisper:<model>" | "disabled"), language and no_speech — true when
    the video is silent, reported honestly instead of hallucinated text.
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
