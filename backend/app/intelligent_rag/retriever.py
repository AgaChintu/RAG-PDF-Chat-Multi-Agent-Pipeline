"""Multi-query FAISS retrieval, RRF merging, reranking, and quality refinement."""

from __future__ import annotations

import hashlib
import logging
import math
import re
from dataclasses import dataclass, field
from typing import Any

from langchain_core.documents import Document
from langchain_core.messages import HumanMessage, SystemMessage

from ..config import Settings, get_settings
from ..services.llm_service import LLMCallResult, LLMService
from ..services.vector_store import VectorStoreService
from .document_profile import compute_document_id
from .schemas import (
    DocumentProfile,
    PlannedSearchQuery,
    QueryPlan,
    RetrievalQualityReport,
    RetrievedChunkRecord,
)

logger = logging.getLogger(__name__)

_PRIORITY_WEIGHT: dict[str, float] = {"high": 1.25, "medium": 1.0, "low": 0.8}


def _stable_chunk_id(
    doc: Document, fallback_doc_id: str
) -> tuple[str, str, str, str, int, int, str | None, str | None]:
    """Return ``(chunk_id, document_id, file_name, doc_type, page, chunk_index, location_label, section_title)``."""
    meta = doc.metadata or {}
    file_name = str(
        meta.get("document_name")
        or meta.get("source_file")
        or meta.get("source")
        or "document.pdf"
    )
    document_id = str(meta.get("document_id") or fallback_doc_id)
    doc_type = str(
        meta.get("document_type")
        or ("docx" if file_name.lower().endswith(".docx") else "pdf")
    ).lower()

    if doc_type == "docx":
        page = 0
        sec_idx = meta.get("section_index", 0)
        section_title = str(meta.get("section_title") or "").strip() or None
        location_label = str(meta.get("location_label") or "").strip() or None
        if not location_label:
            p_start = meta.get("paragraph_start")
            p_end = meta.get("paragraph_end")
            if sec_idx:
                location_label = f"Section {sec_idx}" + (f" ({section_title[:40]})" if section_title else "")
            elif p_start is not None:
                location_label = f"Paragraph {p_start}" if p_end in (None, p_start) else f"Paragraphs {p_start}-{p_end}"
            else:
                location_label = "Document body"
    else:
        raw_page = meta.get("page", 0)
        page = int(raw_page) if str(raw_page).lstrip("-").isdigit() else 0
        sec_idx = 0
        section_title = None
        location_label = str(meta.get("location_label") or "").strip() or None

    raw_cidx = meta.get("chunk_index", -1)
    chunk_index = int(raw_cidx) if str(raw_cidx).lstrip("-").isdigit() else -1
    text_hash = hashlib.sha256(doc.page_content.encode("utf-8", errors="ignore")).hexdigest()[:10]
    chunk_id = f"{document_id}:p{page}:s{sec_idx}:c{chunk_index}:{text_hash}"
    return chunk_id, document_id, file_name, doc_type, page, chunk_index, location_label, section_title


def _tokenize(text: str) -> set[str]:
    return {
        tok
        for tok in re.findall(r"[a-zA-Z0-9_+#.-]{3,}", text.lower())
        if tok not in {"the", "and", "for", "with", "that", "this", "from", "are", "was", "have"}
    }


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b, strict=False))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


@dataclass
class FusedCandidate:
    """Internal mutable candidate during multi-query retrieval, fusion, and reranking."""

    chunk_id: str
    document_id: str
    file_name: str
    document_type: str
    page: int
    display_page: int
    location_label: str | None
    section_title: str | None
    chunk_index: int
    document: Document
    raw_scores: list[float] = field(default_factory=list)
    rrf_score: float = 0.0
    rerank_score: float = 0.0
    matched_queries: list[str] = field(default_factory=list)
    matched_dimensions: list[str] = field(default_factory=list)
    query_hit_count: int = 0

    def to_record(self) -> RetrievedChunkRecord:
        return RetrievedChunkRecord(
            chunk_id=self.chunk_id,
            document_id=self.document_id,
            file_name=self.file_name,
            document_type=self.document_type,
            page=self.page,
            display_page=self.display_page,
            location_label=self.location_label,
            section_title=self.section_title,
            chunk_index=self.chunk_index,
            text=self.document.page_content,
            raw_scores=[round(float(s), 4) for s in self.raw_scores],
            rrf_score=round(float(self.rrf_score), 6),
            rerank_score=round(float(self.rerank_score), 6),
            matched_queries=list(self.matched_queries),
            matched_dimensions=list(self.matched_dimensions),
            query_hit_count=self.query_hit_count,
        )


class MultiQueryRetrieverService:
    """Executes planned queries against the session's existing FAISS index."""

    def __init__(
        self,
        vector_service: VectorStoreService,
        settings: Settings | None = None,
    ) -> None:
        self.vector_service = vector_service
        self.settings = settings or get_settings()

    def retrieve(
        self,
        queries: list[PlannedSearchQuery],
        *,
        default_document_id: str,
        k_per_query: int | None = None,
    ) -> list[tuple[PlannedSearchQuery, list[tuple[Document, float]]]]:
        per_q = k_per_query or self.settings.intelligent_candidates_per_query
        results: list[tuple[PlannedSearchQuery, list[tuple[Document, float]]]] = []
        for pq in queries:
            try:
                hits = self.vector_service.similarity_search_with_score(pq.query, k=per_q)
                results.append((pq, hits))
            except Exception as exc:
                logger.warning("FAISS search failed for planned query '%s': %s", pq.query[:80], exc)
                results.append((pq, []))
        return results


class ResultFusionService:
    """Deduplicates chunks by stable chunk/page identity and merges ranks via RRF."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    def fuse(
        self,
        per_query_hits: list[tuple[PlannedSearchQuery, list[tuple[Document, float]]]],
        *,
        default_document_id: str,
        existing: dict[str, FusedCandidate] | None = None,
    ) -> list[FusedCandidate]:
        rrf_k = max(1, self.settings.intelligent_rrf_k)
        pool: dict[str, FusedCandidate] = dict(existing) if existing else {}

        for pq, hits in per_query_hits:
            weight = _PRIORITY_WEIGHT.get(pq.priority, 1.0)
            for rank_0, (doc, raw_score) in enumerate(hits):
                if not doc.page_content or not doc.page_content.strip():
                    continue
                cid, doc_id, fname, doc_type, page, cidx, loc_label, sec_title = _stable_chunk_id(
                    doc, default_document_id
                )
                display_page = 0 if doc_type == "docx" else (page + 1 if page >= 0 else 1)
                cand = pool.get(cid)
                if cand is None:
                    cand = FusedCandidate(
                        chunk_id=cid,
                        document_id=doc_id,
                        file_name=fname,
                        document_type=doc_type,
                        page=page,
                        display_page=display_page,
                        location_label=loc_label,
                        section_title=sec_title,
                        chunk_index=cidx,
                        document=doc,
                    )
                    pool[cid] = cand
                cand.raw_scores.append(float(raw_score))
                cand.rrf_score += weight / (rrf_k + rank_0 + 1)
                if pq.query not in cand.matched_queries:
                    cand.matched_queries.append(pq.query)
                    cand.query_hit_count += 1
                if pq.dimension and pq.dimension not in cand.matched_dimensions:
                    cand.matched_dimensions.append(pq.dimension)

        fused = sorted(pool.values(), key=lambda c: c.rrf_score, reverse=True)
        return fused[: self.settings.intelligent_max_total_candidates]


class RerankingService:
    """Ranks merged candidates by relevance to original question + dimension diversity."""

    def __init__(
        self,
        vector_service: VectorStoreService,
        settings: Settings | None = None,
    ) -> None:
        self.vector_service = vector_service
        self.settings = settings or get_settings()

    def rerank(
        self,
        candidates: list[FusedCandidate],
        *,
        original_question: str,
        query_plan: QueryPlan,
        top_k: int | None = None,
    ) -> list[FusedCandidate]:
        if not candidates:
            return []

        limit = top_k or self.settings.intelligent_final_top_k
        pool = candidates[: self.settings.intelligent_max_total_candidates]

        # Compute embedding cosine similarity between original question and candidate texts
        # when the session's active embedding model is available (reuses existing config).
        q_emb = self.vector_service.embed_query(original_question)
        doc_embs: list[list[float]] | None = None
        if q_emb is not None:
            doc_embs = self.vector_service.embed_documents(
                [c.document.page_content[:1500] for c in pool]
            )

        q_tokens = _tokenize(original_question)
        comp_tokens: set[str] = set()
        for dim in query_plan.evaluation_framework:
            comp_tokens.update(_tokenize(dim.dimension))
            for comp in dim.required_competencies:
                comp_tokens.update(_tokenize(comp))

        max_rrf = max((c.rrf_score for c in pool), default=1.0) or 1.0

        for idx, cand in enumerate(pool):
            norm_rrf = cand.rrf_score / max_rrf
            c_tokens = _tokenize(cand.document.page_content)
            q_lex = (len(q_tokens & c_tokens) / max(1, len(q_tokens))) if q_tokens else 0.0
            dim_lex = (
                (len(comp_tokens & c_tokens) / max(1, min(len(comp_tokens), 12)))
                if comp_tokens
                else 0.0
            )
            emb_sim = 0.0
            if q_emb is not None and doc_embs is not None and idx < len(doc_embs):
                emb_sim = max(0.0, _cosine_similarity(q_emb, doc_embs[idx]))

            multi_query_bonus = min(cand.query_hit_count, 4) * 0.05
            if q_emb is not None and doc_embs is not None:
                cand.rerank_score = (
                    0.45 * norm_rrf + 0.35 * emb_sim + 0.15 * max(q_lex, dim_lex) + multi_query_bonus
                )
            else:
                cand.rerank_score = 0.60 * norm_rrf + 0.30 * max(q_lex, dim_lex) + multi_query_bonus

        ranked = sorted(pool, key=lambda c: c.rerank_score, reverse=True)

        # Diversity-aware selection: ensure both distinct documents (in multi-doc sessions)
        # and distinct evaluation dimensions get representation before filling remaining slots.
        selected: list[FusedCandidate] = []
        selected_ids: set[str] = set()
        seen_dims: set[str] = set()
        seen_docs: set[str] = set()
        unique_docs = {c.document_id for c in ranked if c.document_id}

        if len(unique_docs) > 1:
            for cand in ranked:
                if len(selected) >= limit:
                    break
                if cand.document_id and cand.document_id not in seen_docs:
                    selected.append(cand)
                    selected_ids.add(cand.chunk_id)
                    seen_docs.add(cand.document_id)
                    if cand.matched_dimensions:
                        seen_dims.add(cand.matched_dimensions[0])

        for cand in ranked:
            if len(selected) >= limit:
                break
            if cand.chunk_id in selected_ids:
                continue
            primary_dim = cand.matched_dimensions[0] if cand.matched_dimensions else "General"
            if primary_dim not in seen_dims:
                selected.append(cand)
                selected_ids.add(cand.chunk_id)
                seen_dims.add(primary_dim)

        for cand in ranked:
            if len(selected) >= limit:
                break
            if cand.chunk_id not in selected_ids:
                selected.append(cand)
                selected_ids.add(cand.chunk_id)

        selected.sort(key=lambda c: c.rerank_score, reverse=True)
        return selected


_REFINEMENT_SYSTEM_PROMPT = """You generate 1 to 3 targeted follow-up search queries for missing dimensions in a FAISS document search.
Output ONLY a JSON object:
{
  "refined_queries": [
    {"query": "self-contained search query", "purpose": "target missing dimension", "dimension": "dimension name", "priority": "high"}
  ]
}"""


class RetrievalEvaluationService:
    """Checks evidence coverage and performs at most one bounded refinement round."""

    def __init__(
        self,
        llm_service: LLMService,
        vector_service: VectorStoreService,
        settings: Settings | None = None,
    ) -> None:
        self.llm_service = llm_service
        self.vector_service = vector_service
        self.settings = settings or get_settings()

    @staticmethod
    def assess_coverage(
        selected: list[FusedCandidate],
        query_plan: QueryPlan,
    ) -> tuple[list[str], list[str]]:
        """Return ``(covered_dimensions, missing_important_dimensions)``."""
        if not query_plan.evaluation_framework:
            return (["Original Question"] if selected else [], [])

        covered: list[str] = []
        missing: list[str] = []
        all_text = "\n".join(c.document.page_content.lower() for c in selected)
        matched_dim_set = {
            d.lower()
            for c in selected
            for d in c.matched_dimensions
        }

        for dim in query_plan.evaluation_framework:
            dim_lower = dim.dimension.lower()
            dim_tokens = _tokenize(dim.dimension)
            comp_tokens = set()
            for comp in dim.required_competencies:
                comp_tokens.update(_tokenize(comp))
            check_tokens = dim_tokens | comp_tokens
            has_term_hit = any(tok in all_text for tok in check_tokens) if check_tokens else False
            has_query_hit = dim_lower in matched_dim_set

            if selected and (has_query_hit or has_term_hit):
                covered.append(dim.dimension)
            elif dim.importance in {"high", "medium"}:
                missing.append(dim.dimension)

        return covered, missing

    def maybe_refine(
        self,
        *,
        question: str,
        profile: DocumentProfile | None,
        query_plan: QueryPlan,
        fused_pool: list[FusedCandidate],
        selected: list[FusedCandidate],
        default_document_id: str,
        model: str | None,
        remaining_llm_budget: int,
        retriever: MultiQueryRetrieverService,
        fusion: ResultFusionService,
        reranker: RerankingService,
        provider: str | None = None,
    ) -> tuple[list[FusedCandidate], RetrievalQualityReport, list[LLMCallResult]]:
        calls: list[LLMCallResult] = []
        covered, missing = self.assess_coverage(selected, query_plan)
        dims_total = len(query_plan.evaluation_framework)

        # Baseline fallback if multi-query search returned nothing at all.
        if not selected:
            try:
                fallback_docs = self.vector_service.similarity_search(
                    question, k=self.settings.retrieval_k
                )
                pq = PlannedSearchQuery(
                    query=question,
                    purpose="Fallback direct question retrieval",
                    dimension="Original Question",
                    priority="high",
                )
                fused_fb = fusion.fuse(
                    [(pq, [(d, 0.0) for d in fallback_docs])],
                    default_document_id=default_document_id,
                )
                reranked_fb = reranker.rerank(
                    fused_fb,
                    original_question=question,
                    query_plan=query_plan,
                )
                cov_fb, miss_fb = self.assess_coverage(reranked_fb, query_plan)
                report = RetrievalQualityReport(
                    is_sufficient=bool(reranked_fb),
                    total_candidates=len(fused_fb),
                    selected_chunks=len(reranked_fb),
                    dimensions_total=dims_total,
                    dimensions_covered=cov_fb,
                    missing_dimensions=miss_fb,
                    refinement_triggered=False,
                    used_baseline_fallback=True,
                    notes="Used original-question baseline retrieval fallback because multi-query returned no chunks.",
                )
                return reranked_fb, report, calls
            except Exception as exc:
                logger.warning("Baseline retrieval fallback failed: %s", exc)
                report = RetrievalQualityReport(
                    is_sufficient=False,
                    total_candidates=0,
                    selected_chunks=0,
                    dimensions_total=dims_total,
                    dimensions_covered=[],
                    missing_dimensions=missing,
                    used_baseline_fallback=True,
                    notes=f"No chunks retrieved: {exc}",
                )
                return [], report, calls

        all_docs_count = len(self.vector_service.get_all_documents())
        # If every indexed chunk in the document was already inspected, another LLM query cannot find unseen pages.
        all_corpus_seen = all_docs_count > 0 and len(fused_pool) >= all_docs_count
        max_rounds = self.settings.intelligent_max_refinement_rounds
        should_refine = (
            max_rounds > 0
            and bool(missing)
            and not all_corpus_seen
            and (
                len(selected) < min(self.settings.intelligent_final_top_k, max(1, all_docs_count))
                or (dims_total > 0 and len(missing) >= max(2, dims_total // 2))
            )
        )

        if not should_refine:
            return (
                selected,
                RetrievalQualityReport(
                    is_sufficient=not missing,
                    total_candidates=len(fused_pool),
                    selected_chunks=len(selected),
                    dimensions_total=dims_total,
                    dimensions_covered=covered,
                    missing_dimensions=missing,
                    refinement_triggered=False,
                    notes="Initial multi-query retrieval covered required dimensions."
                    if not missing
                    else f"Partial coverage; missing evidence for: {', '.join(missing)}.",
                ),
                calls,
            )

        refined_queries: list[PlannedSearchQuery] = []
        # Prefer deterministic query expansion from already-planned framework competencies (0 extra LLM calls).
        for dim_name in missing[:3]:
            dim_obj = next(
                (d for d in query_plan.evaluation_framework if d.dimension == dim_name),
                None,
            )
            if dim_obj and dim_obj.required_competencies:
                terms = ", ".join(dim_obj.required_competencies[:6])
                refined_queries.append(
                    PlannedSearchQuery(
                        query=f"{dim_name}: {terms}",
                        purpose="Targeted deterministic refinement from framework competencies",
                        dimension=dim_name,
                        priority="high",
                    )
                )

        if not refined_queries and remaining_llm_budget > 0:
            try:
                missing_specs = [
                    {
                        "dimension": d.dimension,
                        "competencies": d.required_competencies[:8],
                    }
                    for d in query_plan.evaluation_framework
                    if d.dimension in missing
                ][:3]
                payload = {
                    "question": question,
                    "document_type": query_plan.document_type,
                    "missing_dimensions": missing_specs,
                    "detected_sections": profile.detected_sections[:10] if profile else [],
                }
                res = self.llm_service.invoke_messages_with_failover(
                    [
                        SystemMessage(content=_REFINEMENT_SYSTEM_PROMPT),
                        HumanMessage(content=str(payload)),
                    ],
                    preferred_model=model,
                    selected_provider=provider,
                    temperature=0.1,
                    max_tokens=2000,
                    timeout=self.settings.intelligent_planner_timeout_s,
                    json_mode=True,
                    stage="retrieval_refiner",
                )
                calls.append(res)
                import json

                raw = res.content.strip()
                if raw.startswith("```"):
                    raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw)
                parsed = json.loads(raw)
                for item in parsed.get("refined_queries", [])[:3]:
                    if isinstance(item, dict) and item.get("query"):
                        refined_queries.append(PlannedSearchQuery.model_validate(item))
            except Exception as exc:
                logger.warning("LLM refinement query generation failed, using deterministic queries: %s", exc)

        if not refined_queries:
            for dim_name in missing[:3]:
                dim_obj = next(
                    (d for d in query_plan.evaluation_framework if d.dimension == dim_name),
                    None,
                )
                terms = ", ".join(dim_obj.required_competencies[:5]) if dim_obj else dim_name
                refined_queries.append(
                    PlannedSearchQuery(
                        query=f"{dim_name}: {terms}",
                        purpose="Targeted refinement for missing dimension",
                        dimension=dim_name,
                        priority="high",
                    )
                )

        existing_map = {c.chunk_id: c for c in fused_pool}
        extra_hits = retriever.retrieve(
            refined_queries,
            default_document_id=default_document_id,
        )
        merged_pool = fusion.fuse(
            extra_hits,
            default_document_id=default_document_id,
            existing=existing_map,
        )
        reranked = reranker.rerank(
            merged_pool,
            original_question=question,
            query_plan=query_plan,
        )
        cov_after, miss_after = self.assess_coverage(reranked, query_plan)
        report = RetrievalQualityReport(
            is_sufficient=not miss_after,
            total_candidates=len(merged_pool),
            selected_chunks=len(reranked),
            dimensions_total=dims_total,
            dimensions_covered=cov_after,
            missing_dimensions=miss_after,
            refinement_triggered=True,
            refined_queries=[rq.query for rq in refined_queries],
            notes=(
                "Refinement round improved coverage."
                if len(cov_after) > len(covered)
                else f"Refinement round ran; still missing evidence for: {', '.join(miss_after) or 'none'}."
            ),
        )
        return reranked, report, calls
