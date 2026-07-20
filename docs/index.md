# llm-video-mcp

**Let any coding agent actually *watch* a video — within a token budget.**

An open-source [MCP](https://modelcontextprotocol.io/) server: a video goes in (local file or URL), and the agent gets scene-aware frames, a VAD-gated transcript, and a shot timeline — all shaped to fit the token budget you give it.

```json
{
  "mcpServers": {
    "llm-video-mcp": { "command": "uvx", "args": ["llm-video-mcp"] }
  }
}
```

## Why

- **MCP-native** — the agent calls `analyze_video` / `get_frames_at` / `get_transcript` itself. No human copy-pasting folders of frames.
- **Token budget as input** — `token_budget=8000` reverse-derives frame count, resolution, contact-sheet packing, and transcript truncation. `estimated_tokens ≤ budget`, unit-tested and monotonic.
- **Open timeline layer** — shot table, cuts/min, static/pan/zoom labels. The kind of thing competing tools put behind a paywall; here it's MIT.

## How it works

```
URL (yt-dlp) / local file
   → ffmpeg single-pass scene detection + ≥1 frame/sec floor
   → sliding-window pixel-difference dedup
   → subtitles first, else faster-whisper + Silero VAD (no hallucinations on silence)
   → timeline.json (shots, cuts/min, motion labels)
   → budget controller shapes all of it to your token budget
   → cached by content hash
```

## Real output (unedited excerpt)

60 s game-commentary clip (腾讯视频), `token_budget=8000`, whisper `tiny`:

```json
{
  "plan": {"max_frames": 28, "frame_width": 768, "grid": 4, "estimated_tokens": 8000},
  "timeline": {"shot_count": 28, "cuts_per_min": 27.0},
  "transcript": {"language": "zh", "source": "faster-whisper:tiny"}
}
```

## Comparison

| | claude-real-video | llm-video-mcp |
|---|---|---|
| Agent integration | skill + artifacts folder | **native MCP server** |
| Token control | manual `--max-frames` | **budget → auto-derived parameters** |
| Timeline understanding | Pro ($19+) | **free, MIT** |
| Incremental viewing | — | `get_frames_at(timestamp)` |

## Supported sources

Verified 2026-07-20: **Bilibili**, **腾讯视频**, **优酷**, **微博视频** (no login), **YouTube** (proxy required), **抖音/西瓜** (after `llm-video-mcp bootstrap-cookies` once).

其他平台：请将视频下载为本地文件后使用本地路径输入。

## Links

- [GitHub repository](https://github.com/shkyyy18/llm-video-mcp) — full README, install, development
- [Issues](https://github.com/shkyyy18/llm-video-mcp/issues)
- License: MIT
