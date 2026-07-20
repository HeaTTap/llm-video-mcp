"""End-to-end pipeline tests on ffmpeg-generated synthetic videos."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from llm_video_mcp.pipeline import analyze, frames_at


def test_pipeline_end_to_end(scene_video, tmp_path):
    result = analyze(str(scene_video), token_budget=32_000, do_transcribe=False,
                     cache_root=tmp_path)

    # frames extracted, scene cuts detected (video has 4 hard color cuts)
    assert result["frame_count"] >= 4
    for f in result["frames"]:
        assert (Path(result["frames_dir"]) / f["file"]).exists()
        assert 0 <= f["timestamp_sec"] <= result["duration_sec"]

    # artifacts persisted
    work = Path(result["cache_dir"])
    assert (work / "frames.json").exists()
    assert (work / "timeline.json").exists()

    # timeline: at least the 4 color segments show up as shots
    timeline = result["timeline"]
    assert timeline["shot_count"] >= 4
    assert timeline["cuts_per_min"] > 0
    for shot in timeline["shots"]:
        assert shot["motion"] in ("static", "pan", "zoom")
        assert shot["end_sec"] > shot["start_sec"]

    # budget respected
    assert result["estimated_tokens"] <= 32_000


def test_cache_hit_on_second_call(scene_video, tmp_path):
    r1 = analyze(str(scene_video), token_budget=32_000, do_transcribe=False,
                 cache_root=tmp_path)
    r2 = analyze(str(scene_video), token_budget=32_000, do_transcribe=False,
                 cache_root=tmp_path)
    assert r1["cache_hit"] is False
    assert r2["cache_hit"] is True
    assert r1["frame_count"] == r2["frame_count"]


def _model_echo_whisper(video_path: str, model_size: str, lang):
    """Mock whisper backend whose output depends on model_size and lang."""
    return {"segments": [{"start": 0.0, "end": 1.0,
                          "text": f"transcribed-by-{model_size}-{lang or 'none'}"}],
            "source": f"faster-whisper:{model_size}", "language": lang or "en",
            "no_speech": False}


@pytest.mark.parametrize("override,expect_hit", [
    ({}, True),                                  # identical params -> hit
    ({"whisper_model": "tiny"}, False),          # different model -> miss
    ({"lang": "zh"}, False),                     # different language -> miss
    ({"do_transcribe": False}, False),           # transcription off -> miss
    ({"model": "gemini"}, False),                # different frame pricing -> miss
])
def test_cache_key_covers_output_params(scene_video, tmp_path, override, expect_hit):
    base = dict(token_budget=32_000, whisper_model="base", lang="en",
                do_transcribe=True, model="default",
                whisper_fn=_model_echo_whisper, cache_root=tmp_path)
    r1 = analyze(str(scene_video), **base)
    assert r1["cache_hit"] is False
    r2 = analyze(str(scene_video), **{**base, **override})
    assert r2["cache_hit"] is expect_hit
    if override.get("whisper_model"):
        # recomputed with the new model, not the stale "base" transcript
        assert r2["transcript"]["text"] == "transcribed-by-tiny-en"


def test_whisper_model_irrelevant_when_transcribe_off(scene_video, tmp_path):
    # do_transcribe=False normalizes whisper_model/lang away: no spurious miss
    r1 = analyze(str(scene_video), token_budget=32_000, do_transcribe=False,
                 whisper_model="tiny", cache_root=tmp_path)
    r2 = analyze(str(scene_video), token_budget=32_000, do_transcribe=False,
                 whisper_model="base", cache_root=tmp_path)
    assert r1["cache_hit"] is False
    assert r2["cache_hit"] is True


def test_budget_changes_output(scene_video, tmp_path):
    big = analyze(str(scene_video), token_budget=128_000, do_transcribe=False,
                  cache_root=tmp_path / "big")
    small = analyze(str(scene_video), token_budget=2_000, do_transcribe=False,
                    cache_root=tmp_path / "small")
    assert big["estimated_tokens"] > small["estimated_tokens"]


def test_silent_video_reports_no_speech(silent_video, tmp_path, no_speech_whisper):
    result = analyze(str(silent_video), token_budget=32_000,
                     whisper_fn=no_speech_whisper, cache_root=tmp_path)
    tr = result["transcript"]
    assert tr["no_speech"] is True
    assert tr["text"] == ""  # honest "no speech", no hallucinated text
    assert tr["segments"] == []


def test_frames_at(scene_video, tmp_path):
    result = frames_at(str(scene_video), timestamp=4.0, window=2.0, count=3,
                       cache_root=tmp_path)
    assert len(result["frames"]) == 3
    stamps = [f["timestamp_sec"] for f in result["frames"]]
    assert stamps[0] == 2.0 and stamps[-1] == 6.0
    for f in result["frames"]:
        assert (Path(result["frames_dir"]) / f["file"]).exists()


def test_sidecar_subtitle_preferred(scene_video, tmp_path):
    srt = scene_video.with_suffix(".srt")
    srt.write_text(
        "1\n00:00:00,500 --> 00:00:01,500\nhello world\n\n"
        "2\n00:00:02,000 --> 00:00:03,000\nsecond line\n",
        encoding="utf-8")
    try:
        result = analyze(str(scene_video), token_budget=32_000, cache_root=tmp_path)
        tr = result["transcript"]
        assert tr["source"] == "sidecar_subtitle"
        assert "hello world" in tr["text"]
        assert len(tr["segments"]) == 2
        # transcript.json persisted with real content
        saved = json.loads((Path(result["cache_dir"]) / "transcript.json").read_text())
        assert saved["source"] == "sidecar_subtitle"
    finally:
        srt.unlink(missing_ok=True)
