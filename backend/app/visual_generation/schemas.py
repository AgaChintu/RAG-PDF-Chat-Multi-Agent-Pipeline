"""Pydantic schemas for the AI Visual Generation Engine."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, Field

VisualCategory = Literal["data_oriented", "text_oriented", "mixed", "not_suitable"]
VisualType = Literal[
    "bar_chart",
    "line_chart",
    "pie_chart",
    "comparison_chart",
    "infographic",
    "architecture_diagram",
    "process_diagram",
    "skill_map",
    "conceptual_illustration",
    "none",
]
VisualStatus = Literal[
    "pending",
    "processing",
    "completed",
    "skipped",
    "unavailable",
    "failed",
]
VisualGenerationMode = Literal["auto", "always", "off"]


class ChartDataPoint(BaseModel):
    """One verified numerical data point extracted from the final RAG answer."""

    label: str = Field(..., min_length=1, max_length=120)
    value: float
    unit: str | None = None
    series: str | None = None


class ChartSeriesSpec(BaseModel):
    """Structured chart specification rendered accurately from verified data only."""

    chart_type: Literal["bar", "line", "pie", "comparison"]
    title: str
    subtitle: str | None = None
    unit: str | None = None
    items: list[ChartDataPoint] = Field(default_factory=list)
    source_citations: list[str] = Field(default_factory=list)


class VisualClassificationResult(BaseModel):
    """Decision record produced by Answer Classifier before prompt/chart rendering."""

    category: VisualCategory
    visual_type: VisualType
    should_generate_image: bool
    should_generate_chart: bool
    reason: str
    key_concepts: list[str] = Field(default_factory=list)
    numeric_points: list[ChartDataPoint] = Field(default_factory=list)


class VisualOverlayMetadata(BaseModel):
    """Verified factual overlay elements rendered alongside/above the visual."""

    title: str
    key_takeaway: str
    verified_labels: list[str] = Field(default_factory=list)
    verified_metrics: list[str] = Field(default_factory=list)
    citations: list[str] = Field(default_factory=list)
    note: str | None = None


class VisualGenerationInput(BaseModel):
    """Internal request payload accepted by the shared VisualOrchestrator."""

    request_id: str = Field(..., min_length=1, max_length=128)
    session_id: str = Field(..., min_length=1, max_length=128)
    pipeline: Literal["existing", "intelligent"] = "existing"
    final_answer: str
    citations: list[str] = Field(default_factory=list)
    structured_data: dict[str, Any] | list[Any] | None = None
    document_metadata: dict[str, Any] | None = None
    mode_override: VisualGenerationMode | None = None
    visual_brief: dict[str, Any] | None = None


class VisualResult(BaseModel):
    """Lightweight metadata returned to chat responses, polling, and `/visuals/*` endpoints."""

    request_id: str
    visual_id: str | None = None
    visual_status: VisualStatus
    visual_type: VisualType = "none"
    classification: VisualCategory = "not_suitable"
    image_url: str | None = None
    chart_url: str | None = None
    chart_spec: ChartSeriesSpec | None = None
    image_provider: str = "cloudflare"
    image_model: str = "@cf/black-forest-labs/flux-1-schnell"
    source_pipeline: Literal["existing", "intelligent"] = "existing"
    prompt_used: str | None = None
    overlay: VisualOverlayMetadata | None = None
    width: int | None = None
    height: int | None = None
    mime_type: str | None = None
    file_size_bytes: int | None = None
    steps: int | None = None
    duration_ms: float = 0.0
    reason: str | None = None
    error: str | None = None
    error_category: str | None = None
    created_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
