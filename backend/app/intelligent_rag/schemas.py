"""Pydantic schemas for the Intelligent RAG pipeline (Pipeline 2)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator


class DocumentProfile(BaseModel):
    """Lightweight, session-scoped profile of the uploaded PDF."""

    document_id: str
    session_id: str
    file_name: str
    document_type: str = "General Document"
    title: str = ""
    main_subject: str = ""
    detected_sections: list[str] = Field(default_factory=list)
    key_entities: list[str] = Field(default_factory=list)
    technical_terms: list[str] = Field(default_factory=list)
    domain_terms: list[str] = Field(default_factory=list)
    main_topics: list[str] = Field(default_factory=list)
    important_dates_numbers: list[str] = Field(default_factory=list)
    total_pages: int = 0
    total_chunks: int = 0
    generated_by: Literal["llm", "heuristic"] = "heuristic"
    created_at: str = ""


class EvaluationDimension(BaseModel):
    """One domain-knowledge dimension derived by the Query Planner."""

    dimension: str = Field(..., min_length=1)
    importance: Literal["high", "medium", "low"] = "medium"
    required_competencies: list[str] = Field(default_factory=list)

    @field_validator("importance", mode="before")
    @classmethod
    def _normalize_importance(cls, value: object) -> str:
        text = str(value or "medium").strip().lower()
        return text if text in {"high", "medium", "low"} else "medium"


class PlannedSearchQuery(BaseModel):
    """One purpose-built retrieval query produced by the Query Planner."""

    query: str = Field(..., min_length=2)
    purpose: str = "Evidence retrieval"
    dimension: str = "General"
    priority: Literal["high", "medium", "low"] = "medium"

    @field_validator("priority", mode="before")
    @classmethod
    def _normalize_priority(cls, value: object) -> str:
        text = str(value or "medium").strip().lower()
        return text if text in {"high", "medium", "low"} else "medium"


class QueryPlan(BaseModel):
    """Validated structured output from the Intelligent LLM Query Planner."""

    document_type: str = "General Document"
    user_objective: str = "Answer user question using document evidence"
    domain: str = "General"
    industry: str = "General"
    subject: str = "Document Subject"
    evaluation_framework: list[EvaluationDimension] = Field(default_factory=list)
    search_queries: list[PlannedSearchQuery] = Field(default_factory=list)
    answer_requirements: list[str] = Field(default_factory=list)
    used_fallback: bool = False
    fallback_reason: str | None = None


class RetrievedChunkRecord(BaseModel):
    """Traceable retrieved chunk with raw FAISS and fusion/rerank scores."""

    chunk_id: str
    document_id: str
    file_name: str
    document_type: str = "pdf"
    page: int = 0
    display_page: int = 0
    location_label: str | None = None
    section_title: str | None = None
    chunk_index: int
    text: str
    raw_scores: list[float] = Field(default_factory=list)
    rrf_score: float = 0.0
    rerank_score: float = 0.0
    matched_queries: list[str] = Field(default_factory=list)
    matched_dimensions: list[str] = Field(default_factory=list)
    query_hit_count: int = 0


class RetrievalQualityReport(BaseModel):
    """Assessment of evidence coverage across planned dimensions."""

    is_sufficient: bool = True
    total_candidates: int = 0
    selected_chunks: int = 0
    dimensions_total: int = 0
    dimensions_covered: list[str] = Field(default_factory=list)
    missing_dimensions: list[str] = Field(default_factory=list)
    refinement_triggered: bool = False
    refined_queries: list[str] = Field(default_factory=list)
    used_baseline_fallback: bool = False
    notes: str = ""


class CitationCheckResult(BaseModel):
    """Post-generation citation and page-reference validation summary."""

    referenced_pages: list[int] = Field(default_factory=list)
    valid_pages: list[int] = Field(default_factory=list)
    unverified_pages: list[int] = Field(default_factory=list)
    has_unverified_citations: bool = False
    claims_marked_unverified: int = 0
    validation_note: str = ""


class TokenUsageSummary(BaseModel):
    """Aggregated token usage when returned by the LLM provider."""

    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None
    calls_with_usage: int = 0


class IntelligentPipelineTrace(BaseModel):
    """Structured observability & UI transparency payload (no private CoT)."""

    request_id: str
    session_id: str
    pipeline: Literal["intelligent"] = "intelligent"
    document_profile: DocumentProfile | None = None
    query_plan: QueryPlan
    retrieved_chunks: list[RetrievedChunkRecord] = Field(default_factory=list)
    retrieval_quality: RetrievalQualityReport
    citation_validation: CitationCheckResult
    stage_timings_ms: dict[str, float] = Field(default_factory=dict)
    llm_calls: int = 0
    provider_used: str | None = None
    model_used: str | None = None
    requested_provider: str | None = None
    requested_model: str | None = None
    fallback_used: bool = False
    fallback_timestamp: str | None = None
    token_usage: TokenUsageSummary = Field(default_factory=TokenUsageSummary)
    fallback_events: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
