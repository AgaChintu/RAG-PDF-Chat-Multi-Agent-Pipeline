"""
Pydantic Schemas

Request and response models for the API.
These ensure type safety and automatic validation.

FastAPI uses these models to build OpenAPI ``components.schemas`` — compare with ``/docs`` while learning.
"""


from typing import Any, Literal

from pydantic import BaseModel, Field

from ..intelligent_rag.schemas import DocumentProfile, IntelligentPipelineTrace
from ..visual_generation.schemas import VisualGenerationMode, VisualResult

# ============================================================================
# Request Models
# ============================================================================

class QuestionRequest(BaseModel):
    """
    Request body for asking questions about a PDF.
    
    Attributes:
        question: The user's question about the document
        model: Optional model override (uses default if not specified)
        include_sources: Whether to include source chunks in response
        pipeline: Execution pipeline ("existing" baseline or "intelligent" RAG)
        visual_mode: Optional override for downstream visual generation ("auto", "always", "off")
    """
    question: str = Field(..., min_length=1, max_length=2000)
    model: str | None = None
    provider: Literal["openrouter", "groq"] | None = None
    include_sources: bool = False
    pipeline: Literal["existing", "intelligent"] = "existing"
    visual_mode: VisualGenerationMode | None = None


class CompareRequest(BaseModel):
    """Request body for running both pipelines side-by-side on the same input."""

    question: str = Field(..., min_length=1, max_length=2000)
    model: str | None = None
    provider: Literal["openrouter", "groq"] | None = None
    include_sources: bool = True
    visual_mode: VisualGenerationMode | None = None


# ============================================================================
# Response Models
# ============================================================================

class AnswerResponse(BaseModel):
    """
    Response containing the AI-generated answer.
    
    Attributes:
        answer: The generated answer text
        model_used: Which model generated the response
        sources: Optional list of source chunks used
        processing_time: Time taken to generate response
        pipeline_used: Pipeline that produced the response
        intelligent_trace: Structured trace when pipeline_used == "intelligent"
    """
    answer: str
    request_id: str | None = None
    model_used: str | None = None
    provider_used: str | None = None
    requested_provider: str | None = None
    fallback_used: bool = False
    fallback_reason: str | None = None
    sources: list[str] | None = None
    processing_time: float | None = None
    pipeline_used: Literal["existing", "intelligent"] | None = None
    intelligent_trace: IntelligentPipelineTrace | None = None
    visual: VisualResult | None = None


class UploadResponse(BaseModel):
    """
    Response after PDF upload and processing.
    
    Attributes:
        message: Success message
        chunks_created: Number of text chunks created
        file_name: Name of uploaded file
        document_profile: Optional cached profile for Intelligent RAG
    """
    message: str
    chunks_created: int
    file_name: str | None = None
    document_profile: DocumentProfile | None = None


class StatusResponse(BaseModel):
    """
    System status response.
    
    Attributes:
        status: Current status (running, error, etc.)
        message: Human-readable status message
        pdf_loaded: Whether a PDF is currently loaded
        model: Currently configured model
    """
    status: str = "running"
    message: str
    pdf_loaded: bool = False
    model: str | None = None


class ModelInfo(BaseModel):
    """
    Information about an available AI model.
    
    Attributes:
        id: Model identifier
        name: Human-readable name
        provider: Which provider serves this model
        is_default: Whether this is the default model
    """
    id: str
    name: str
    provider: str
    is_default: bool = False


class ProviderSummaryInfo(BaseModel):
    """Availability & default-model summary for a selectable LLM provider."""

    id: str
    label: str
    configured: bool
    is_default: bool = False
    default_model: str


class ModelsResponse(BaseModel):
    """
    Response listing available models.
    
    Attributes:
        models: List of available models
        default_model: Current default model ID
        default_provider: Default LLM provider ID
        providers: Selectable provider readiness summaries
    """
    models: list[ModelInfo]
    default_model: str
    default_provider: str = "openrouter"
    providers: list[ProviderSummaryInfo] = Field(default_factory=list)


class RuntimeProviderRow(BaseModel):
    """One row in the public runtime / provider dashboard."""

    id: str
    display_name: str
    llm_ready: bool
    embedding_ready: bool
    status: str


class PipelineObservabilityStats(BaseModel):
    """Per-pipeline or per-role LLM runtime counters."""

    total_calls: int = 0
    successful_calls: int = 0
    failed_calls: int = 0
    rate_limit_429_count: int = 0
    fallback_count: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    total_duration_ms: float = 0.0
    last_provider_used: str | None = None
    last_model_used: str | None = None
    cache_hits: int = 0
    cache_misses: int = 0
    cache_hit_rate: float = 0.0


class ProviderRateStateRow(BaseModel):
    """Per-provider concurrency & rate-limit state."""

    max_concurrency: int = 2
    in_flight: int = 0
    total_calls: int = 0
    successful_calls: int = 0
    failed_calls: int = 0
    rate_limit_429_count: int = 0
    consecutive_429s: int = 0
    cooldown_remaining_s: float = 0.0
    last_retry_after_s: float | None = None
    last_limit_source: str | None = None
    rate_limit_headers: dict[str, str] = Field(default_factory=dict)


class LLMObservabilitySnapshot(BaseModel):
    """Structured LLM request orchestration & cache observability snapshot."""

    concurrency: dict[str, int] = Field(default_factory=dict)
    pipelines: dict[str, PipelineObservabilityStats] = Field(default_factory=dict)
    intelligent_roles: dict[str, PipelineObservabilityStats] = Field(default_factory=dict)
    providers: dict[str, ProviderRateStateRow] = Field(default_factory=dict)


class RuntimeSummaryResponse(BaseModel):
    """Aggregated provider health for ``GET /runtime-summary`` (SPA dashboard)."""

    status: str
    providers: int
    working: int
    app_version: str
    default_model: str
    providers_detail: list[RuntimeProviderRow]
    pipeline_agents: int = 7
    embedding_chain_steps: int = 0
    llm_providers_ready: int = 0
    rate_limit_upload_per_minute: int = 0
    rate_limit_ask_per_minute: int = 0
    max_vector_sessions: int = 0
    faiss_session_max_age_days: int = 0
    total_pdf_uploads: int = 0
    total_chat_completions: int = 0
    llm_observability: LLMObservabilitySnapshot | None = None


class ErrorResponse(BaseModel):
    """
    Standard error response.
    
    Attributes:
        detail: Error message
        error_code: Optional error code for programmatic handling
    """
    detail: str
    error_code: str | None = None


class AgentStepInfo(BaseModel):
    """
    Information about an agent pipeline step.
    
    Used for debugging and transparency about RAG process.
    
    Attributes:
        agent: Name of the agent
        input_summary: Summary of input data
        output_summary: Summary of output data
        duration_ms: Processing time in milliseconds
    """
    agent: str
    input_summary: str
    output_summary: str
    duration_ms: float


class BaselineChunkPreview(BaseModel):
    """Chunk summary captured from Pipeline 1 for side-by-side comparison."""

    page: int
    display_page: int
    chunk_index: int | None = None
    file_name: str | None = None
    text: str


class BaselineCompareSide(BaseModel):
    """Pipeline 1 (Existing RAG) output in comparison mode."""

    pipeline: Literal["existing"] = "existing"
    request_id: str | None = None
    success: bool
    answer: str
    model_used: str | None = None
    provider_used: str | None = None
    fallback_used: bool = False
    fallback_reason: str | None = None
    processing_time: float
    sources: list[str] = Field(default_factory=list)
    retrieved_chunks: list[BaselineChunkPreview] = Field(default_factory=list)
    agent_steps: list[AgentStepInfo] = Field(default_factory=list)
    visual: VisualResult | None = None
    error: str | None = None


class IntelligentCompareSide(BaseModel):
    """Pipeline 2 (Intelligent RAG) output in comparison mode."""

    pipeline: Literal["intelligent"] = "intelligent"
    request_id: str | None = None
    success: bool
    answer: str
    model_used: str | None = None
    provider_used: str | None = None
    fallback_used: bool = False
    fallback_reason: str | None = None
    processing_time: float
    sources: list[str] = Field(default_factory=list)
    trace: IntelligentPipelineTrace
    visual: VisualResult | None = None
    error: str | None = None


class ComparisonSummary(BaseModel):
    """Objective, evidence-based summary comparing both pipeline runs."""

    existing_chunk_count: int
    intelligent_chunk_count: int
    existing_unique_pages: list[int] = Field(default_factory=list)
    intelligent_unique_pages: list[int] = Field(default_factory=list)
    additional_pages_in_intelligent: list[int] = Field(default_factory=list)
    generated_query_count: int = 0
    dimensions_total: int = 0
    dimensions_covered: list[str] = Field(default_factory=list)
    missing_dimensions: list[str] = Field(default_factory=list)
    existing_answer_chars: int = 0
    intelligent_answer_chars: int = 0
    existing_time_s: float = 0.0
    intelligent_time_s: float = 0.0
    notes: list[str] = Field(default_factory=list)


class CompareResponse(BaseModel):
    """Side-by-side comparison response for teacher demonstration."""

    question: str
    session_id: str
    model_requested: str | None = None
    provider_requested: str | None = None
    existing: BaselineCompareSide
    intelligent: IntelligentCompareSide
    summary: ComparisonSummary
