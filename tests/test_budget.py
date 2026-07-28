"""Unit tests for the token budget controller (core differentiator)."""

from llm_video_mcp.budget import estimate_frame_tokens, plan

BUDGETS = [1_000, 4_000, 8_000, 32_000, 128_000]


def test_estimated_tokens_never_exceed_budget():
    for b in BUDGETS:
        p = plan(b, duration_sec=300)
        assert p.estimated_tokens <= b, (b, p)


def test_estimated_tokens_monotonically_increase_with_budget():
    estimates = [plan(b, duration_sec=300).estimated_tokens for b in BUDGETS]
    assert estimates == sorted(estimates), estimates
    # and strictly: tightening the budget must actually reduce output
    assert len(set(estimates)) == len(estimates), estimates


def test_quality_monotonic_with_budget():
    """As budget grows, resolution never shrinks and grid packing never grows."""
    plans = [plan(b, duration_sec=300) for b in BUDGETS]
    widths = [p.frame_width for p in plans]
    grids = [p.grid for p in plans]
    assert widths == sorted(widths), widths
    assert grids == sorted(grids, reverse=True), grids


def test_tight_budget_escalates_to_contact_sheets():
    generous = plan(128_000, duration_sec=300)
    tight = plan(1_000, duration_sec=300)
    assert generous.grid == 1
    assert tight.grid >= 4
    assert tight.frame_width <= generous.frame_width
    assert tight.transcript_max_chars < generous.transcript_max_chars


def test_same_video_different_budgets_differ_significantly():
    small = plan(8_000, duration_sec=300)
    large = plan(128_000, duration_sec=300)
    assert large.estimated_tokens >= 4 * small.estimated_tokens


def test_model_override_improves_quality_tier():
    """Cheaper per-frame pricing buys a higher quality tier at the same budget."""
    custom = {"base": 100, "ref_pixels": 768 * 768, "mode": "area"}
    p_default = plan(8_000, duration_sec=300)
    p_cheap = plan(8_000, duration_sec=300, model_config=custom)
    assert p_cheap.frame_width >= p_default.frame_width
    assert p_cheap.grid <= p_default.grid
    assert p_cheap.estimated_tokens <= 8_000


def test_known_models_present():
    for m in ("claude", "gpt", "gemini", "kimi", "default"):
        assert estimate_frame_tokens(768, 768, m) > 0


def test_area_scaling():
    full = estimate_frame_tokens(768, 768, "claude")
    half = estimate_frame_tokens(384, 384, "claude")
    assert half < full


def test_invalid_budget_rejected():
    try:
        plan(0)
    except ValueError:
        pass
    else:
        raise AssertionError("plan(0) should raise ValueError")

    try:
        plan(-100)
    except ValueError:
        pass
    else:
        raise AssertionError("plan(-100) should raise ValueError")


def test_budget_boundary_duration_sec():
    p0 = plan(1_000, duration_sec=0)
    assert p0.estimated_tokens <= 1_000

    p_neg = plan(1_000, duration_sec=-10)
    assert p_neg.estimated_tokens <= 1_000


def test_extractor_extract_at_boundary_timestamps(tmp_path):
    from pathlib import Path
    from unittest.mock import patch, MagicMock
    from llm_video_mcp.extractor import extract_at

    mock_proc = MagicMock()
    mock_proc.returncode = 0

    def mock_ffmpeg(cmd):
        for arg in cmd:
            if arg.endswith(".jpg"):
                Path(arg).touch()
        return mock_proc

    with patch("llm_video_mcp.extractor.run_ffmpeg", side_effect=mock_ffmpeg):
        res = extract_at("dummy.mp4", [-5.0, 0.0, 100.0], tmp_path)
        assert len(res) == 3
        assert res[0]["timestamp_sec"] == -5.0
        assert res[1]["timestamp_sec"] == 0.0

