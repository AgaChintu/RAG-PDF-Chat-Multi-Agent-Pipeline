"""
Intelligent RAG Pipeline (Pipeline 2)

Provides an independent, domain-aware, LLM-planned RAG pipeline alongside the
existing 7-agent baseline pipeline:
- Document Profile generation & per-session caching
- Intelligent LLM Query Planner (intent, domain framework, query decomposition)
- Multi-query FAISS retrieval, deduplication & RRF fusion, reranking, quality check
- Evidence-based synthesis & citation validation
"""

from .orchestrator import IntelligentRAGOrchestrator, IntelligentRunResult

__all__ = ["IntelligentRAGOrchestrator", "IntelligentRunResult"]
