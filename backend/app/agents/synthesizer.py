"""
Synthesizer Agent

Generates the final answer using the LLM based on
the filtered context and question.
"""

from typing import Any

from langchain_core.documents import Document

from ..services.llm_service import (
    AllProvidersFailedError,
    IncompatibleModelError,
    LLMService,
)
from .base_agent import BaseAgent


class SynthesizerAgent(BaseAgent):
    """
    Agent responsible for generating answers using LLM.
    
    Takes filtered context chunks and the original question,
    then uses the LLM to generate a comprehensive answer.
    
    Usage:
        synthesizer = SynthesizerAgent(llm_service)
        answer = synthesizer.execute((question, chunks), context)
    """
    
    def __init__(self, llm_service: LLMService):
        """
        Initialize the synthesizer agent.
        
        Args:
            llm_service: LLM service instance
        """
        super().__init__(
            name="synthesizer",
            description="Generates answers using LLM"
        )
        self.llm_service = llm_service
    
    def process(
        self,
        input_data: tuple[str, list[Document]],
        context: dict[str, Any]
    ) -> str:
        """
        Generate answer from question and context.
        
        Args:
            input_data: Tuple of (question, filtered_chunks)
            context: Pipeline context (may contain model override)
            
        Returns:
            Generated answer string
        """
        question, chunks = input_data
        model = context.get("model")
        provider = context.get("provider")

        # LLMService handles provider/model selection and failover internally; this agent
        # passes user intent (provider/question/model) plus retrieved context docs.
        try:
            svc_cls = type(self.llm_service)
            use_meta = (
                getattr(svc_cls, "generate_answer_with_meta", None) is not None
                and (
                    svc_cls is LLMService
                    or getattr(svc_cls, "generate_answer", None) is LLMService.generate_answer
                    or getattr(svc_cls, "generate_answer_with_meta", None) is not LLMService.generate_answer_with_meta
                )
            )
            if use_meta:
                meta_kwargs: dict[str, Any] = {
                    "question": question,
                    "context_docs": chunks,
                    "model": model,
                    "selected_provider": provider,
                    "request_id": context.get("request_id"),
                }
                if context.get("custom_instructions"):
                    meta_kwargs["custom_instructions"] = context["custom_instructions"]
                res = self.llm_service.generate_answer_with_meta(**meta_kwargs)
                answer = res.content
                model_used = res.model_used
                processing_time = round(res.duration_ms / 1000.0, 4)
                context["provider_used"] = res.provider
                context["requested_provider"] = res.requested_provider
                context["fallback_used"] = res.fallback_used
                context["fallback_reason"] = res.fallback_reason
            else:
                answer, model_used, processing_time = self.llm_service.generate_answer(
                    question=question,
                    context_docs=chunks,
                    model=model,
                )
                context["provider_used"] = provider or getattr(self.llm_service, "default_provider", None)
                context["requested_provider"] = provider
                context["fallback_used"] = False
                context["fallback_reason"] = None
        except AllProvidersFailedError as exc:
            context["llm_error_meta"] = {
                "error_category": exc.error_category,
                "failed_providers": exc.failed_providers,
                "retry_after_seconds": exc.retry_after_s,
            }
            raise
        except IncompatibleModelError:
            context["llm_error_meta"] = {
                "error_category": "incompatible_model",
                "failed_providers": [provider] if provider else [],
                "retry_after_seconds": None,
            }
            raise

        # Store metadata in context
        context["model_used"] = model_used
        context["llm_processing_time"] = processing_time
        context["answer_length"] = len(answer)

        return answer
