"""Request and response schemas for Chat Export (PDF & DOCX)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from ..visual_generation.schemas import ChartSeriesSpec, VisualOverlayMetadata

ExportFormat = Literal["pdf", "docx"]


class ExportVisualRef(BaseModel):
    """Lightweight visual reference attached to an exported answer."""

    visual_id: str | None = None
    visual_status: str | None = None
    visual_type: str | None = None
    image_url: str | None = None
    chart_url: str | None = None
    chart_spec: ChartSeriesSpec | None = None
    overlay: VisualOverlayMetadata | None = None
    mime_type: str | None = None


class ExportCompareSide(BaseModel):
    """One pipeline side from a Comparison Mode Q&A exchange."""

    pipeline: str
    answer: str = ""
    model_used: str | None = None
    provider_used: str | None = None
    processing_time: float | None = None
    sources: list[str] = Field(default_factory=list)
    visual: ExportVisualRef | None = None


class ExportComparisonPayload(BaseModel):
    """Side-by-side comparison payload attached to an exported exchange."""

    existing: ExportCompareSide | None = None
    intelligent: ExportCompareSide | None = None
    summary_notes: list[str] = Field(default_factory=list)


class ExportExchangeItem(BaseModel):
    """Single chronological Q&A exchange selected for export."""

    exchange_id: str = Field(..., min_length=1, max_length=128)
    index: int = Field(..., ge=1)
    question: str = Field(..., min_length=1)
    answer: str = ""
    timestamp: str | None = None
    pipeline_used: str | None = None
    provider_used: str | None = None
    model_used: str | None = None
    sources: list[str] = Field(default_factory=list)
    status: str | None = None
    visual: ExportVisualRef | None = None
    comparison: ExportComparisonPayload | None = None


class ChatExportRequest(BaseModel):
    """Request body for generating an exported PDF or DOCX conversation document."""

    format: ExportFormat = "pdf"
    conversation_title: str | None = None
    session_name: str | None = None
    selected_ids: list[str] | None = None
    exchanges: list[ExportExchangeItem] = Field(..., min_length=1)

    def select_ordered_exchanges(self) -> list[ExportExchangeItem]:
        """Return selected exchanges strictly in original chronological order."""
        items = self.exchanges
        if self.selected_ids is not None:
            wanted = {sid.strip() for sid in self.selected_ids if sid and sid.strip()}
            items = [item for item in items if item.exchange_id in wanted]
        return sorted(items, key=lambda item: item.index)
