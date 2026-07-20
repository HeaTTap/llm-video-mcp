"""Shared fixtures: synthetic test videos generated with ffmpeg."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest


def _ffmpeg(args: list[str]) -> None:
    proc = subprocess.run(["ffmpeg", "-hide_banner", "-y", *args],
                          capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg failed: {proc.stderr[-1000:]}")


@pytest.fixture(scope="session")
def scene_video(tmp_path_factory) -> Path:
    """8 s video with 4 hard cuts between distinct colors + a tone audio track."""
    out = tmp_path_factory.mktemp("media") / "scenes.mp4"
    _ffmpeg([
        "-f", "lavfi", "-i", "color=red:size=320x240:duration=2:rate=10",
        "-f", "lavfi", "-i", "color=green:size=320x240:duration=2:rate=10",
        "-f", "lavfi", "-i", "color=blue:size=320x240:duration=2:rate=10",
        "-f", "lavfi", "-i", "color=yellow:size=320x240:duration=2:rate=10",
        "-f", "lavfi", "-i", "sine=frequency=440:duration=8",
        "-filter_complex",
        "[0:v][1:v][2:v][3:v]concat=n=4:v=1:a=0[v]",
        "-map", "[v]", "-map", "4:a",
        "-pix_fmt", "yuv420p", "-c:v", "libx264", "-c:a", "aac",
        str(out),
    ])
    return out


@pytest.fixture(scope="session")
def silent_video(tmp_path_factory) -> Path:
    """4 s video with video only, no audio track at all."""
    out = tmp_path_factory.mktemp("media") / "silent.mp4"
    _ffmpeg([
        "-f", "lavfi", "-i", "testsrc2=size=320x240:duration=4:rate=10",
        "-pix_fmt", "yuv420p", "-c:v", "libx264", "-an",
        str(out),
    ])
    return out


@pytest.fixture()
def no_speech_whisper():
    """Mock whisper backend that mimics VAD gating on a silent video."""
    def fake(video_path: str, model_size: str, lang):
        return {"segments": [], "source": f"faster-whisper:{model_size}",
                "language": lang or "en", "no_speech": True}
    return fake
