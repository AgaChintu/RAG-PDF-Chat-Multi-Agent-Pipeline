/**
 * TypeScript Type Definitions
 *
 * Central location for all shared types and interfaces used throughout the application.
 * This ensures type safety and provides clear contracts for data structures.
 */

// ============================================================================
// Chat & Message Types
// ============================================================================

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  timestamp: Date;
}

export type RagPipelineId = "existing" | "intelligent";

export type LlmProviderId = "openrouter" | "groq";

export type VisualGenerationMode = "auto" | "always" | "off";
export type VisualStatus =
  | "pending"
  | "processing"
  | "completed"
  | "skipped"
  | "unavailable"
  | "failed";
export type VisualCategory =
  | "data_oriented"
  | "text_oriented"
  | "mixed"
  | "not_suitable";
export type VisualType =
  | "bar_chart"
  | "line_chart"
  | "pie_chart"
  | "comparison_chart"
  | "infographic"
  | "architecture_diagram"
  | "process_diagram"
  | "skill_map"
  | "conceptual_illustration"
  | "none";

export interface ChartDataPoint {
  label: string;
  value: number;
  unit?: string | null;
  series?: string | null;
}

export interface ChartSeriesSpec {
  chart_type: "bar" | "line" | "pie" | "comparison";
  title: string;
  subtitle?: string | null;
  unit?: string | null;
  items: ChartDataPoint[];
  source_citations: string[];
}

export interface VisualOverlayMetadata {
  title: string;
  key_takeaway: string;
  verified_labels: string[];
  verified_metrics: string[];
  citations: string[];
  note?: string | null;
}

export interface VisualResult {
  request_id: string;
  visual_id?: string | null;
  visual_status: VisualStatus;
  visual_type: VisualType;
  classification: VisualCategory;
  image_url?: string | null;
  chart_url?: string | null;
  chart_spec?: ChartSeriesSpec | null;
  image_provider: string;
  image_model: string;
  source_pipeline: RagPipelineId;
  prompt_used?: string | null;
  overlay?: VisualOverlayMetadata | null;
  width?: number | null;
  height?: number | null;
  mime_type?: string | null;
  file_size_bytes?: number | null;
  steps?: number | null;
  duration_ms: number;
  reason?: string | null;
  error?: string | null;
  error_category?: string | null;
  created_at?: string;
}

export interface ProviderSummaryInfo {
  id: LlmProviderId | string;
  label: string;
  configured: boolean;
  is_default: boolean;
  default_model?: string | null;
}

export interface DocumentProfile {
  document_id: string;
  session_id: string;
  file_name: string;
  document_type: string;
  title: string;
  main_subject: string;
  detected_sections: string[];
  key_entities: string[];
  technical_terms: string[];
  domain_terms: string[];
  main_topics: string[];
  important_dates_numbers: string[];
  total_pages: number;
  total_chunks: number;
  generated_by: "llm" | "heuristic";
  created_at: string;
}

export interface EvaluationDimension {
  dimension: string;
  importance: "high" | "medium" | "low";
  required_competencies: string[];
}

export interface PlannedSearchQuery {
  query: string;
  purpose: string;
  dimension: string;
  priority: "high" | "medium" | "low";
}

export interface QueryPlan {
  document_type: string;
  user_objective: string;
  domain: string;
  industry: string;
  subject: string;
  evaluation_framework: EvaluationDimension[];
  search_queries: PlannedSearchQuery[];
  answer_requirements: string[];
  used_fallback: boolean;
  fallback_reason?: string | null;
}

export type DocumentFormat = "pdf" | "docx";

export interface IndexedDocumentInfo {
  document_id: string;
  file_name: string;
  document_type: DocumentFormat | string;
  file_size: number;
  chunks_created: number;
  total_pages?: number | null;
  section_count?: number | null;
  status: string;
  uploaded_at?: string | null;
}

export interface DocumentUploadItemResult {
  file_name: string;
  document_id?: string | null;
  document_type?: DocumentFormat | string | null;
  file_size: number;
  chunks_created: number;
  total_pages?: number | null;
  section_count?: number | null;
  status: "success" | "failed";
  error?: string | null;
}

export interface RetrievedChunkRecord {
  chunk_id: string;
  document_id: string;
  file_name: string;
  document_type?: DocumentFormat | string;
  page: number;
  display_page: number;
  location_label?: string | null;
  section_title?: string | null;
  chunk_index: number;
  text: string;
  raw_scores: number[];
  rrf_score: number;
  rerank_score: number;
  matched_queries: string[];
  matched_dimensions: string[];
  query_hit_count: number;
}

export interface RetrievalQualityReport {
  is_sufficient: boolean;
  total_candidates: number;
  selected_chunks: number;
  dimensions_total: number;
  dimensions_covered: string[];
  missing_dimensions: string[];
  refinement_triggered: boolean;
  refined_queries: string[];
  used_baseline_fallback: boolean;
  notes: string;
}

export interface CitationCheckResult {
  referenced_pages: number[];
  valid_pages: number[];
  unverified_pages: number[];
  has_unverified_citations: boolean;
  claims_marked_unverified: number;
  validation_note: string;
}

export interface TokenUsageSummary {
  prompt_tokens?: number | null;
  completion_tokens?: number | null;
  total_tokens?: number | null;
  calls_with_usage: number;
}

export interface IntelligentPipelineTrace {
  request_id: string;
  session_id: string;
  pipeline: "intelligent";
  document_profile?: DocumentProfile | null;
  query_plan: QueryPlan;
  retrieved_chunks: RetrievedChunkRecord[];
  retrieval_quality: RetrievalQualityReport;
  citation_validation: CitationCheckResult;
  stage_timings_ms: Record<string, number>;
  llm_calls: number;
  requested_provider?: string | null;
  requested_model?: string | null;
  provider_used?: string | null;
  model_used?: string | null;
  token_usage: TokenUsageSummary;
  fallback_used?: boolean;
  fallback_timestamp?: string | null;
  fallback_events: string[];
  errors: string[];
}

export interface BaselineChunkPreview {
  page: number;
  display_page: number;
  document_type?: DocumentFormat | string;
  location_label?: string | null;
  chunk_index?: number | null;
  file_name?: string | null;
  text: string;
}

export interface AgentStepInfo {
  agent: string;
  input_summary: string;
  output_summary: string;
  duration_ms: number;
}

export interface BaselineCompareSide {
  pipeline: "existing";
  request_id?: string | null;
  success: boolean;
  answer: string;
  model_used?: string | null;
  provider_used?: string | null;
  requested_provider?: string | null;
  fallback_used?: boolean;
  fallback_reason?: string | null;
  processing_time: number;
  sources: string[];
  retrieved_chunks: BaselineChunkPreview[];
  agent_steps: AgentStepInfo[];
  visual?: VisualResult | null;
  error?: string | null;
}

export interface IntelligentCompareSide {
  pipeline: "intelligent";
  request_id?: string | null;
  success: boolean;
  answer: string;
  model_used?: string | null;
  provider_used?: string | null;
  requested_provider?: string | null;
  fallback_used?: boolean;
  fallback_reason?: string | null;
  processing_time: number;
  sources: string[];
  trace: IntelligentPipelineTrace;
  visual?: VisualResult | null;
  error?: string | null;
}

export interface ComparisonSummary {
  existing_chunk_count: number;
  intelligent_chunk_count: number;
  existing_unique_pages: number[];
  intelligent_unique_pages: number[];
  additional_pages_in_intelligent: number[];
  generated_query_count: number;
  dimensions_total: number;
  dimensions_covered: string[];
  missing_dimensions: string[];
  existing_answer_chars: number;
  intelligent_answer_chars: number;
  existing_time_s: number;
  intelligent_time_s: number;
  notes: string[];
}

export interface CompareResponse {
  question: string;
  session_id: string;
  model_requested?: string | null;
  provider_requested?: string | null;
  existing: BaselineCompareSide;
  intelligent: IntelligentCompareSide;
  summary: ComparisonSummary;
}

export interface ChatEntry {
  /** Stable id for React keys and session export; optional on legacy IndexedDB rows */
  id?: string;
  requestId?: string;
  question: string;
  answer: string;
  timestamp?: Date;
  sources?: string[];
  modelUsed?: string;
  providerUsed?: string;
  requestedProvider?: string;
  fallbackUsed?: boolean;
  fallbackReason?: string;
  pipelineUsed?: RagPipelineId;
  commandUsed?: string;
  intelligentTrace?: IntelligentPipelineTrace;
  visual?: VisualResult | null;
  comparison?: CompareResponse;
  /** Distinguishes a completed answer from a mid-stream interrupted partial answer */
  status?: "completed" | "interrupted";
}

export type ExportFormat = "pdf" | "docx";

export interface ExportVisualRef {
  visual_id?: string | null;
  visual_status?: string | null;
  visual_type?: string | null;
  image_url?: string | null;
  chart_url?: string | null;
  chart_spec?: ChartSeriesSpec | null;
  overlay?: VisualOverlayMetadata | null;
  mime_type?: string | null;
}

export interface ExportCompareSide {
  pipeline: string;
  answer: string;
  model_used?: string | null;
  provider_used?: string | null;
  processing_time?: number | null;
  sources?: string[];
  visual?: ExportVisualRef | null;
}

export interface ExportComparisonPayload {
  existing?: ExportCompareSide | null;
  intelligent?: ExportCompareSide | null;
  summary_notes?: string[];
}

export interface ExportExchangeItem {
  exchange_id: string;
  index: number;
  question: string;
  answer: string;
  timestamp?: string | null;
  pipeline_used?: string | null;
  provider_used?: string | null;
  model_used?: string | null;
  sources?: string[];
  status?: string | null;
  visual?: ExportVisualRef | null;
  comparison?: ExportComparisonPayload | null;
}

export interface ChatExportRequest {
  format: ExportFormat;
  conversation_title?: string | null;
  session_name?: string | null;
  selected_ids?: string[];
  exchanges: ExportExchangeItem[];
}

export interface ChatState {
  messages: ChatMessage[];
  isLoading: boolean;
  error: string | null;
}

// ============================================================================
// PDF & Document Types
// ============================================================================

export interface PDFDocument {
  id: string;
  fileName: string;
  fileSize: number;
  uploadedAt: Date;
  chunksCreated?: number;
}

export interface PDFUploadState {
  isUploading: boolean;
  isLoaded: boolean;
  document: PDFDocument | null;
  error: string | null;
}

// ============================================================================
// API Types
// ============================================================================

export type CommandCategory =
  | "General"
  | "RAG"
  | "Document Analysis"
  | "Programming"
  | "Research"
  | "Writing"
  | "Data Analysis"
  | "Education"
  | "Custom";

export const COMMAND_CATEGORIES: CommandCategory[] = [
  "General",
  "RAG",
  "Document Analysis",
  "Programming",
  "Research",
  "Writing",
  "Data Analysis",
  "Education",
  "Custom",
];

export interface CommandConfiguration {
  include_uploaded_docs: boolean;
  use_conversation_history: boolean;
  include_citations: boolean;
  enable_web_search: boolean;
  structured_output: boolean;
  preferred_language?: string | null;
  preferred_format?: string | null;
  required_variables: string[];
  optional_variables: string[];
}

export interface SlashCommandItem {
  id: string;
  user_id: string;
  name: string;
  description: string;
  instructions: string;
  category: CommandCategory;
  configuration: CommandConfiguration;
  is_builtin: boolean;
  action_type: "prompt" | "export_chat";
  created_at: string;
  updated_at: string;
  usage_count: number;
  last_used_at?: string | null;
  is_favorite: boolean;
}

export interface CommandUsageSummary {
  total_commands: number;
  total_executions: number;
  favorite_count: number;
  recently_used_ids: string[];
  most_used_ids: string[];
}

export interface CommandListResponse {
  commands: SlashCommandItem[];
  summary: CommandUsageSummary;
}

export interface CreateCommandRequest {
  name: string;
  description: string;
  instructions: string;
  category: CommandCategory;
  configuration: CommandConfiguration;
  is_favorite?: boolean;
}

export interface UpdateCommandRequest {
  name?: string;
  description?: string;
  instructions?: string;
  category?: CommandCategory;
  configuration?: CommandConfiguration;
  is_favorite?: boolean;
}

export interface CommandPreviewRequest {
  name: string;
  description?: string;
  instructions: string;
  category: CommandCategory;
  configuration: CommandConfiguration;
  sample_input?: string;
  variable_values?: Record<string, string>;
  document_names?: string[];
}

export interface CommandPreviewResponse {
  command_name: string;
  description: string;
  category: CommandCategory;
  detected_variables: string[];
  missing_required_variables: string[];
  configuration_summary: string[];
  assembled_prompt: string;
}

export interface ImportCommandItemResult {
  name: string;
  final_name?: string | null;
  status:
    | "created"
    | "replaced"
    | "renamed"
    | "skipped"
    | "duplicate_conflict"
    | "invalid";
  reason?: string | null;
}

export interface ImportCommandsResponse {
  requires_confirmation: boolean;
  total_submitted: number;
  created_count: number;
  replaced_count: number;
  renamed_count: number;
  skipped_count: number;
  conflict_names: string[];
  invalid_count: number;
  results: ImportCommandItemResult[];
  commands: SlashCommandItem[];
}

export interface AuthUserInfo {
  id: string;
  email?: string | null;
}

export interface AuthSessionResponse {
  user: AuthUserInfo;
  access_token?: string | null;
  refresh_token?: string | null;
  expires_in?: number | null;
  email_confirmation_required?: boolean;
  message: string;
}

export interface AuthStatusResponse {
  configured: boolean;
  reason?: string | null;
  authenticated: boolean;
  user?: AuthUserInfo | null;
}

export interface GuestCommandExecutionPayload {
  id?: string | null;
  name: string;
  description?: string;
  instructions: string;
  category: CommandCategory;
  configuration: CommandConfiguration;
}

export interface AskQuestionRequest {
  question: string;
  model?: string;
  provider?: LlmProviderId;
  include_sources?: boolean;
  pipeline?: RagPipelineId;
  visual_mode?: VisualGenerationMode;
  command_id?: string | null;
  command_name?: string | null;
  command_payload?: GuestCommandExecutionPayload | null;
  command_variables?: Record<string, string> | null;
  conversation_history?: Array<{ question: string; answer: string }> | null;
}

export interface AskQuestionResponse {
  answer: string;
  request_id?: string | null;
  sources?: string[];
  model_used?: string;
  provider_used?: string;
  requested_provider?: string;
  fallback_used?: boolean;
  fallback_reason?: string | null;
  processing_time?: number;
  pipeline_used?: RagPipelineId;
  command_used?: string | null;
  intelligent_trace?: IntelligentPipelineTrace | null;
  visual?: VisualResult | null;
}

export interface UploadResponse {
  message: string;
  chunks_created: number;
  file_name?: string | null;
  document_profile?: DocumentProfile | null;
  total_files_submitted?: number;
  successful_files?: number;
  failed_files?: number;
  total_session_chunks?: number;
  documents?: DocumentUploadItemResult[];
  session_documents?: IndexedDocumentInfo[];
}

export interface SessionDocumentsResponse {
  documents: IndexedDocumentInfo[];
  total_documents: number;
  total_chunks: number;
}

export interface DeleteDocumentResponse {
  message: string;
  document_id: string;
  file_name?: string | null;
  removed_chunks: number;
  remaining_documents: number;
  remaining_chunks: number;
  documents: IndexedDocumentInfo[];
}

export interface StatusResponse {
  status: string;
  message: string;
  pdf_loaded?: boolean;
  documents_loaded?: number;
  total_chunks?: number;
}

export interface RuntimeProviderRow {
  id: string;
  display_name: string;
  llm_ready: boolean;
  embedding_ready: boolean;
  status: string;
}

export interface PipelineObservabilityStats {
  total_calls: number;
  successful_calls: number;
  failed_calls: number;
  rate_limit_429_count: number;
  fallback_count: number;
  prompt_tokens: number;
  completion_tokens: number;
  total_tokens: number;
  total_duration_ms: number;
  last_provider_used?: string | null;
  last_model_used?: string | null;
  cache_hits: number;
  cache_misses: number;
  cache_hit_rate: number;
}

export interface ProviderRateStateRow {
  max_concurrency: number;
  in_flight: number;
  total_calls: number;
  successful_calls: number;
  failed_calls: number;
  rate_limit_429_count: number;
  consecutive_429s: number;
  cooldown_remaining_s: number;
  last_retry_after_s?: number | null;
  last_limit_source?: string | null;
  rate_limit_headers?: Record<string, string>;
}

export interface LLMObservabilitySnapshot {
  concurrency: Record<string, number>;
  pipelines: Record<string, PipelineObservabilityStats>;
  intelligent_roles: Record<string, PipelineObservabilityStats>;
  providers: Record<string, ProviderRateStateRow>;
}

export interface RuntimeSummary {
  status: string;
  providers: number;
  working: number;
  app_version: string;
  default_model: string;
  providers_detail: RuntimeProviderRow[];
  pipeline_agents?: number;
  embedding_chain_steps?: number;
  llm_providers_ready?: number;
  rate_limit_upload_per_minute?: number;
  rate_limit_ask_per_minute?: number;
  max_vector_sessions?: number;
  faiss_session_max_age_days?: number;
  total_pdf_uploads?: number;
  total_chat_completions?: number;
  llm_observability?: LLMObservabilitySnapshot | null;
}

export interface APIError {
  detail: string;
  status_code?: number;
}

// ============================================================================
// AI Model Types
// ============================================================================

export type AIProvider =
  | "openrouter"
  | "groq"
  | "gemini"
  | "openai"
  | "huggingface";

export interface AIModel {
  id: string;
  name: string;
  provider: AIProvider;
  description?: string;
  maxTokens?: number;
  isDefault?: boolean;
}

/**
 * Static model catalogue used as a client-side fallback before the backend
 * /models endpoint responds.  The ModelSelector also fetches live models.
 */
/** Aligned with `backend/app/config.py` `AI_PROVIDERS` verified live free model IDs. */
export const AI_MODELS: AIModel[] = [
  {
    id: "openrouter/free",
    name: "OpenRouter Free Router",
    provider: "openrouter",
    description: "Auto-picks a currently active :free model",
    isDefault: true,
  },
  {
    id: "nvidia/nemotron-3.5-super-vl:free",
    name: "Nemotron 3.5 Super VL (free)",
    provider: "openrouter",
    description: "NVIDIA Nemotron 3.5 free tier (1M context)",
  },
  {
    id: "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free",
    name: "Nemotron 3 Nano 30B (free)",
    provider: "openrouter",
    description: "Efficient NVIDIA reasoning free model",
  },
  {
    id: "baidu/ernie-5.5-flash-preview:free",
    name: "ERNIE 5.5 Flash (free)",
    provider: "openrouter",
    description: "Fast free model with structured JSON support",
  },
  {
    id: "google/gemma-4-26b-a4b-it:free",
    name: "Gemma 4 26B (free)",
    provider: "openrouter",
    description: "Google Gemma 4 via OpenRouter free tier",
  },
  {
    id: "google/gemma-4-31b-it:free",
    name: "Gemma 4 31B (free)",
    provider: "openrouter",
    description: "Larger Google Gemma 4 via OpenRouter free tier",
  },
  {
    id: "openai/gpt-oss-120b",
    name: "GPT-OSS 120B (Groq)",
    provider: "groq",
    description: "Fast Groq LPU — primary Groq fallback",
  },
  {
    id: "openai/gpt-oss-20b",
    name: "GPT-OSS 20B (Groq)",
    provider: "groq",
    description: "Faster Groq gpt-oss for simple Q&A",
  },
  {
    id: "qwen/qwen3.6-27b",
    name: "Qwen 3.6 27B (Groq)",
    provider: "groq",
    description: "Groq Qwen replacement for deprecated Llama IDs",
  },
  {
    id: "gpt-4o-mini",
    name: "GPT-4o Mini (direct)",
    provider: "openai",
    description: "Direct OpenAI API (paid optional)",
  },
  {
    id: "gpt-4o",
    name: "GPT-4o (direct)",
    provider: "openai",
    description: "Direct OpenAI API (paid optional)",
  },
  {
    id: "gpt-4-turbo",
    name: "GPT-4 Turbo (direct)",
    provider: "openai",
    description: "Direct OpenAI API (paid optional)",
  },
  {
    id: "gemini-2.5-flash",
    name: "Gemini 2.5 Flash",
    provider: "gemini",
    description: "Free-tier Flash — best price-performance",
  },
  {
    id: "gemini-2.5-flash-lite",
    name: "Gemini 2.5 Flash-Lite",
    provider: "gemini",
    description: "Free-tier Flash-Lite — fastest Gemini",
  },
  {
    id: "gemini-flash-latest",
    name: "Gemini Flash (latest)",
    provider: "gemini",
    description: "Rolling latest Flash",
  },
  {
    id: "gemini-2.0-flash",
    name: "Gemini 2.0 Flash",
    provider: "gemini",
    description: "Stable 2.0 generation",
  },
  {
    id: "mistralai/Mistral-7B-Instruct-v0.3",
    name: "Mistral 7B (HF)",
    provider: "huggingface",
    description: "Open-weight Mistral via HuggingFace",
  },
  {
    id: "HuggingFaceH4/zephyr-7b-beta",
    name: "Zephyr 7B (HF)",
    provider: "huggingface",
    description: "HuggingFace fine-tuned assistant",
  },
  {
    id: "meta-llama/Meta-Llama-3-8B-Instruct",
    name: "Llama 3 8B Instruct (HF)",
    provider: "huggingface",
    description: "Meta Llama 3 via HuggingFace router",
  },
];

// ============================================================================
// UI Component Types
// ============================================================================

export type ButtonVariant =
  | "default"
  | "destructive"
  | "outline"
  | "secondary"
  | "ghost"
  | "link";

export type ButtonSize = "default" | "sm" | "lg" | "icon";

export type BadgeVariant =
  | "default"
  | "secondary"
  | "destructive"
  | "outline"
  | "success"
  | "warning";

export type AnimationDirection = "up" | "down" | "left" | "right" | "none";

export interface ScrollRevealProps {
  children: React.ReactNode;
  direction?: AnimationDirection;
  delay?: number;
  duration?: number;
  className?: string;
}

// ============================================================================
// Feature & Section Types
// ============================================================================

export interface Feature {
  icon: React.ReactNode;
  title: string;
  description: string;
}

export interface HowItWorksStep {
  step: number;
  title: string;
  description: string;
  icon: React.ReactNode;
}

export interface TechStackItem {
  name: string;
  icon: React.ReactNode;
  category: "frontend" | "backend" | "ai" | "database";
  description?: string;
}
