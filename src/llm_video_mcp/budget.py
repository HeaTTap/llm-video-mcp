"""Token budget controller.

Reverse-derives extraction parameters (frame count, resolution, contact-sheet
grid, transcript truncation) from a token budget and a target model's
frame-token pricing. This is the core differentiator of llm-video-mcp.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

# Rough tokens per character of transcript text (English-ish average; CJK is
# denser, so this stays conservative for truncation purposes).
TEXT_TOKENS_PER_CHAR = 0.3

# Share of the budget reserved for frames vs. text (transcript + timeline).
FRAME_SHARE = 0.7


@dataclass(frozen=True)
class ModelFrameCost:
    """How a model charges image tokens for one frame.

    mode="area": tokens ~= base * (w * h) / ref_pixels  (e.g. Claude: w*h/750)
    mode="flat": tokens ~= base regardless of resolution (e.g. Gemini tiles)
    """

    base: int
    ref_pixels: int = 768 * 768
    mode: str = "area"


# Built-in static estimate table. Numbers are approximations of published
# pricing rules; users can override with `model_config` in plan().
MODEL_FRAME_TOKEN_TABLE: dict[str, ModelFrameCost] = {
    "claude": ModelFrameCost(base=786, ref_pixels=768 * 768, mode="area"),
    "gpt": ModelFrameCost(base=765, ref_pixels=768 * 768, mode="area"),
    "gemini": ModelFrameCost(base=258, mode="flat"),
    "kimi": ModelFrameCost(base=1024, mode="flat"),
    "default": ModelFrameCost(base=800, ref_pixels=768 * 768, mode="area"),
}


@dataclass(frozen=True)
class BudgetPlan:
    token_budget: int
    model: str
    max_frames: int
    frame_width: int
    grid: int  # frames packed per image: 1 (none), 4 (2x2), 9 (3x3)
    scene_threshold: float
    transcript_max_chars: int
    estimated_tokens: int

    def to_dict(self) -> dict:
        return asdict(self)


def estimate_frame_tokens(width: int, height: int, model: str = "default",
                          model_config: dict | None = None) -> int:
    """Estimated image tokens for one frame of the given size."""
    cost = _resolve_cost(model, model_config)
    if cost.mode == "flat":
        return cost.base
    return max(1, round(cost.base * (width * height) / cost.ref_pixels))


def _resolve_cost(model: str, model_config: dict | None) -> ModelFrameCost:
    if model_config:
        return ModelFrameCost(
            base=int(model_config["base"]),
            ref_pixels=int(model_config.get("ref_pixels", 768 * 768)),
            mode=model_config.get("mode", "area"),
        )
    return MODEL_FRAME_TOKEN_TABLE.get(model, MODEL_FRAME_TOKEN_TABLE["default"])


def _per_frame_cost(width: int, grid: int, model: str, model_config: dict | None) -> float:
    """Token cost per source frame when frames are packed `grid`-to-one image."""
    image_tokens = estimate_frame_tokens(width, width, model, model_config)
    return image_tokens / grid


# Quality ladder, best first: (frame/contact-sheet width, grid).
_LADDER: list[tuple[int, int]] = [(768, 1), (768, 4), (512, 4), (512, 9), (384, 9), (256, 9)]


def plan(token_budget: int, duration_sec: float = 60.0, model: str = "default",
         model_config: dict | None = None) -> BudgetPlan:
    """Derive extraction parameters from a token budget.

    Guarantees: estimated_tokens <= token_budget, and estimated_tokens is
    monotonically non-increasing as the budget shrinks.
    """
    if token_budget <= 0:
        raise ValueError("token_budget must be positive")

    frame_budget = int(token_budget * FRAME_SHARE)
    text_budget = token_budget - frame_budget
    transcript_max_chars = max(0, int(text_budget / TEXT_TOKENS_PER_CHAR))

    # Desired frame count scales with duration (roughly one frame per 8 s).
    desired = int(min(max(duration_sec / 8.0, 8), 120))

    width, grid = _LADDER[-1]
    for cand_width, cand_grid in _LADDER:
        per = _per_frame_cost(cand_width, cand_grid, model, model_config)
        if per > 0 and frame_budget // per >= desired:
            width, grid = cand_width, cand_grid
            break

    per_frame = _per_frame_cost(width, grid, model, model_config)
    max_frames = max(1, int(frame_budget // per_frame)) if per_frame > 0 else 1

    # Tighter budgets raise the scene threshold (fewer, more distinct frames);
    # generous budgets lower it to catch subtle cuts.
    if max_frames < 20:
        scene_threshold = 0.45
    elif max_frames > 100:
        scene_threshold = 0.2
    else:
        scene_threshold = 0.3

    estimated = int(max_frames * per_frame) + int(transcript_max_chars * TEXT_TOKENS_PER_CHAR)

    return BudgetPlan(
        token_budget=token_budget,
        model=model,
        max_frames=max_frames,
        frame_width=width,
        grid=grid,
        scene_threshold=scene_threshold,
        transcript_max_chars=transcript_max_chars,
        estimated_tokens=estimated,
    )
