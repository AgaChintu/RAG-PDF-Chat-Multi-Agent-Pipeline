"""AI Visual Generation Engine (Cloudflare Workers AI FLUX.1 Schnell + Accurate Charts)."""

from .chart_generator import build_chart_spec, render_chart_svg
from .image_generator import (
    CloudflareImageGenerator,
    VisualGenerationError,
    decode_base64_image_string,
    get_visual_request_manager,
    inspect_and_validate_image_bytes,
    redact_cloudflare_secrets,
)
from .image_storage import VisualImageStorage, prune_stale_visual_sessions
from .prompt_builder import build_prompt_and_overlay
from .schemas import (
    ChartDataPoint,
    ChartSeriesSpec,
    VisualCategory,
    VisualClassificationResult,
    VisualGenerationInput,
    VisualGenerationMode,
    VisualOverlayMetadata,
    VisualResult,
    VisualStatus,
    VisualType,
)
from .visual_classifier import classify_answer_for_visual, extract_verified_numeric_points
from .visual_orchestrator import VisualOrchestrator

__all__ = [
    "ChartDataPoint",
    "ChartSeriesSpec",
    "CloudflareImageGenerator",
    "VisualCategory",
    "VisualClassificationResult",
    "VisualGenerationError",
    "VisualGenerationInput",
    "VisualGenerationMode",
    "VisualImageStorage",
    "VisualOrchestrator",
    "VisualOverlayMetadata",
    "VisualResult",
    "VisualStatus",
    "VisualType",
    "build_chart_spec",
    "build_prompt_and_overlay",
    "classify_answer_for_visual",
    "decode_base64_image_string",
    "extract_verified_numeric_points",
    "get_visual_request_manager",
    "inspect_and_validate_image_bytes",
    "prune_stale_visual_sessions",
    "redact_cloudflare_secrets",
    "render_chart_svg",
]
