"""Transcription: embedded/sidecar subtitles first, faster-whisper with VAD as fallback."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

from .ffmpeg_utils import ffmpeg_path, has_subtitle_stream

_TS_RE = re.compile(
    r"(\d{1,2}):(\d{2}):(\d{2})[,.](\d{3})\s*-->\s*(\d{1,2}):(\d{2}):(\d{2})[,.](\d{3})"
)


def _to_sec(h: str, m: str, s: str, ms: str) -> float:
    return int(h) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000.0


def parse_srt(text: str) -> list[dict]:
    segments = []
    for block in re.split(r"\n\s*\n", text.replace("\r\n", "\n")):
        match = _TS_RE.search(block)
        if not match:
            continue
        g = match.groups()
        start, end = _to_sec(*g[:4]), _to_sec(*g[4:])
        body = block[match.end():].strip()
        body = re.sub(r"<[^>]+>", "", body)
        body = " ".join(line.strip() for line in body.splitlines() if line.strip())
        if body:
            segments.append({"start": round(start, 3), "end": round(end, 3), "text": body})
    return segments


def find_sidecar_subtitle(video_path: str) -> Path | None:
    p = Path(video_path)
    for ext in (".srt", ".vtt", ".ass"):
        cand = p.with_suffix(ext)
        if cand.exists():
            return cand
    return None


def extract_embedded_subtitle(video_path: str, out_path: Path) -> bool:
    proc = subprocess.run(
        [ffmpeg_path(), "-hide_banner", "-y", "-i", video_path,
         "-map", "0:s:0", str(out_path)],
        capture_output=True, text=True, check=False,
    )
    return proc.returncode == 0 and out_path.exists() and out_path.stat().st_size > 0


def transcribe(video_path: str, model_size: str = "base", lang: str | None = None,
               whisper_fn=None) -> dict:
    """Return {segments, source, language, no_speech}.

    Priority: sidecar subtitle > embedded subtitle > faster-whisper (VAD-gated).
    `whisper_fn` can inject a custom backend (tests); signature
    whisper_fn(video_path, model_size, lang) -> dict like this one.
    """
    sidecar = find_sidecar_subtitle(video_path)
    if sidecar:
        segments = parse_srt(sidecar.read_text(encoding="utf-8", errors="replace"))
        return {"segments": segments, "source": "sidecar_subtitle",
                "language": lang, "no_speech": len(segments) == 0}

    if has_subtitle_stream(video_path):
        tmp = Path(video_path).with_name(Path(video_path).stem + ".extracted.srt")
        if extract_embedded_subtitle(video_path, tmp):
            segments = parse_srt(tmp.read_text(encoding="utf-8", errors="replace"))
            tmp.unlink(missing_ok=True)
            return {"segments": segments, "source": "embedded_subtitle",
                    "language": lang, "no_speech": len(segments) == 0}

    if whisper_fn is not None:
        return whisper_fn(video_path, model_size, lang)
    return _whisper_transcribe(video_path, model_size, lang)


def _whisper_transcribe(video_path: str, model_size: str, lang: str | None) -> dict:
    from faster_whisper import WhisperModel  # lazy: heavy dep

    model = WhisperModel(model_size, device="cpu", compute_type="int8")
    segments_iter, info = model.transcribe(video_path, vad_filter=True, language=lang)
    segments = [
        {"start": round(s.start, 3), "end": round(s.end, 3), "text": s.text.strip()}
        for s in segments_iter if s.text.strip()
    ]
    return {
        "segments": segments,
        "source": f"faster-whisper:{model_size}",
        "language": info.language,
        "no_speech": len(segments) == 0,
    }
