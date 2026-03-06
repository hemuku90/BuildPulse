"""RAG-based AI diagnosis engine using LangGraph for agent orchestration."""

from __future__ import annotations

import json
import re
import time
from typing import Any, Literal

import structlog
from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel

from src.ai.knowledge import KnowledgeBase
from src.ai.prompts import (
    CHAT_CONTEXT_PROMPT,
    CHAT_SYSTEM_PROMPT,
    ROOT_CAUSE_ANALYSIS_PROMPT,
    SYSTEM_PROMPT,
)
from src.config import settings
from src.embeddings.generator import EmbeddingGenerator
from src.models.schemas import (
    ChatResponse,
    ConfidenceLevel,
    DiagnosisResult,
)
from src.observability.metrics import (
    ACTIVE_DIAGNOSES,
    DIAGNOSIS_LATENCY,
    DIAGNOSIS_TOTAL,
)
from src.vectordb.pgvector import PgVectorStore

logger = structlog.get_logger()


def _get_llm():
    """Get the configured LLM provider."""
    provider = settings.llm.llm_provider

    if provider == "anthropic":
        from langchain_anthropic import ChatAnthropic

        return ChatAnthropic(
            model=settings.llm.llm_model,
            api_key=settings.llm.anthropic_api_key,
            temperature=settings.llm.llm_temperature,
            max_tokens=settings.llm.llm_max_tokens,
        )
    elif provider == "openai":
        from langchain_openai import ChatOpenAI

        return ChatOpenAI(
            model=settings.llm.llm_model,
            api_key=settings.llm.openai_api_key,
            temperature=settings.llm.llm_temperature,
            max_tokens=settings.llm.llm_max_tokens,
        )
    elif provider == "huggingface":
        from langchain_huggingface import ChatHuggingFace, HuggingFaceEndpoint

        hf_kwargs = {
            "repo_id": settings.llm.llm_model,
            "task": "text-generation",
            "max_new_tokens": settings.llm.llm_max_tokens,
            "do_sample": False,
            "repetition_penalty": 1.03,
            "huggingfacehub_api_token": settings.llm.huggingface_api_token,
        }
        # Override with dedicated endpoint URL if provided
        if settings.llm.huggingface_model_url.strip():
            hf_kwargs.pop("repo_id")
            hf_kwargs["endpoint_url"] = settings.llm.huggingface_model_url.strip()

        llm = HuggingFaceEndpoint(**hf_kwargs)
        return ChatHuggingFace(llm=llm)
    else:
        # Local LLM via OpenAI-compatible API
        from langchain_openai import ChatOpenAI

        return ChatOpenAI(
            model=settings.llm.llm_model,
            base_url="http://localhost:11434/v1",
            api_key="not-needed",
            temperature=settings.llm.llm_temperature,
        )


class DiagnosisEngine:
    """Core AI diagnosis engine implementing RAG pipeline."""

    def __init__(self):
        self.llm = _get_llm()
        self.embedder = EmbeddingGenerator()
        self.vector_store = PgVectorStore()
        self.knowledge_base = KnowledgeBase()
        self.knowledge_base.load_documents()

    async def diagnose(
        self,
        job_name: str,
        build_number: int,
        build_info: dict[str, Any] | None = None,
    ) -> DiagnosisResult:
        """Run full RAG diagnosis pipeline on a failed build."""
        ACTIVE_DIAGNOSES.inc()
        start = time.monotonic()
        log = logger.bind(job=job_name, build=build_number)

        try:
            log.info("starting_diagnosis")

            # Step 1: Retrieve error-heavy log chunks for this build
            error_chunks = await self._retrieve_error_chunks(
                job_name, build_number
            )

            # Step 2: Build a query from error chunks and search for similar failures
            query_text = self._build_query_from_chunks(error_chunks)
            query_embedding = await self.embedder.embed_single(query_text)

            # Step 3: Retrieve similar historical incidents
            historical = await self.vector_store.search_historical(
                query_embedding=query_embedding, limit=5
            )

            # Step 4: Retrieve KB context
            kb_results = self.knowledge_base.search_local(query_text, top_k=3)
            kb_context = "\n\n".join(
                f"### {name}\n{content[:1000]}" for name, content in kb_results
            )

            # Step 5: Build prompt and call LLM
            log_chunks_text = "\n\n---\n\n".join(
                f"[Stage: {c.get('stage', 'unknown')}] "
                f"[Lines {c.get('line_start', '?')}-{c.get('line_end', '?')}] "
                f"[Severity: {c.get('severity', 'INFO')}]\n"
                f"{c.get('chunk_text', '')[:2000]}"
                for c in error_chunks[:10]
            )

            historical_text = "\n\n".join(
                f"- [{h.get('error_category', 'unknown')}] "
                f"{h.get('root_cause', 'N/A')} -> Resolution: {h.get('resolution', 'N/A')}"
                for h in historical[:5]
            ) or "No similar historical incidents found."

            prompt = ROOT_CAUSE_ANALYSIS_PROMPT.format(
                job_name=job_name,
                build_number=build_number,
                status=build_info.get("status", "FAILURE") if build_info else "FAILURE",
                branch=build_info.get("branch", "unknown") if build_info else "unknown",
                duration=build_info.get("duration", "unknown") if build_info else "unknown",
                log_chunks=log_chunks_text,
                historical_incidents=historical_text,
                knowledge_context=kb_context or "No relevant KB entries found.",
            )

            response = await self.llm.ainvoke(
                [SystemMessage(content=SYSTEM_PROMPT), HumanMessage(content=prompt)]
            )

            # Step 6: Parse LLM response
            result = self._parse_diagnosis(
                response.content, job_name, build_number, error_chunks
            )

            elapsed = time.monotonic() - start
            DIAGNOSIS_LATENCY.observe(elapsed)
            DIAGNOSIS_TOTAL.labels(confidence=result.confidence.value).inc()

            log.info(
                "diagnosis_complete",
                confidence=result.confidence.value,
                category=result.error_category,
                elapsed=f"{elapsed:.2f}s",
            )
            return result

        finally:
            ACTIVE_DIAGNOSES.dec()

    async def _retrieve_error_chunks(
        self, job_name: str, build_number: int
    ) -> list[dict[str, Any]]:
        """Get all chunks for a build, prioritizing errors."""
        all_chunks = await self.vector_store.get_build_chunks(
            job_name, build_number, limit=200
        )

        # Sort: errors first, then by line number
        severity_order = {"FATAL": 0, "ERROR": 1, "WARNING": 2, "INFO": 3, "DEBUG": 4}
        all_chunks.sort(
            key=lambda c: (
                severity_order.get(c.get("severity", "INFO"), 4),
                c.get("line_start", 0),
            )
        )
        return all_chunks

    def _build_query_from_chunks(self, chunks: list[dict]) -> str:
        """Extract key error messages to form a search query."""
        error_lines = []
        for chunk in chunks[:5]:
            text = chunk.get("chunk_text", "")
            stacktrace = chunk.get("stacktrace", "")
            if stacktrace:
                error_lines.append(stacktrace[:500])
            else:
                # Extract lines containing ERROR/FATAL
                for line in text.split("\n"):
                    if any(kw in line.upper() for kw in ["ERROR", "FATAL", "FAILED", "EXCEPTION"]):
                        error_lines.append(line.strip()[:200])
                        if len(error_lines) >= 10:
                            break
        return "\n".join(error_lines[:10]) or "Build failure"

    def _parse_diagnosis(
        self,
        llm_response: str,
        job_name: str,
        build_number: int,
        chunks: list[dict],
    ) -> DiagnosisResult:
        """Parse the LLM JSON response into a DiagnosisResult."""
        # Extract JSON from response
        json_match = re.search(r"```json\s*(.*?)\s*```", llm_response, re.DOTALL)
        if json_match:
            raw = json_match.group(1)
        else:
            # Try parsing the entire response as JSON
            raw = llm_response

        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            # Fallback: treat entire response as unstructured
            data = {
                "root_cause": llm_response[:500],
                "explanation": llm_response,
                "suggested_fix": "Please review the full log output manually.",
                "confidence": "LOW",
                "error_category": "unknown",
            }

        confidence_map = {
            "HIGH": ConfidenceLevel.HIGH,
            "MEDIUM": ConfidenceLevel.MEDIUM,
            "LOW": ConfidenceLevel.LOW,
        }

        def _ensure_str(val: Any) -> str:
            if isinstance(val, list):
                return "\n".join(str(item) for item in val)
            return str(val) if val else ""

        return DiagnosisResult(
            job_name=job_name,
            build_number=build_number,
            root_cause=_ensure_str(data.get("root_cause", "Unable to determine")),
            explanation=_ensure_str(data.get("explanation", "")),
            suggested_fix=_ensure_str(data.get("suggested_fix", "")),
            confidence=confidence_map.get(
                data.get("confidence", "").upper(), ConfidenceLevel.LOW
            ),
            error_category=data.get("error_category", "unknown"),
            relevant_log_chunks=[c.get("id", "") for c in chunks[:10]],
        )

    async def chat(
        self,
        message: str,
        job_name: str | None = None,
        build_number: int | None = None,
        history: list[dict[str, str]] | None = None,
    ) -> ChatResponse:
        """Conversational debugging interface with RAG context."""
        # Build context from relevant chunks
        log_chunks_text = ""
        historical_text = ""

        if job_name and build_number:
            # Retrieve chunks relevant to the question
            query_embedding = await self.embedder.embed_single(message)
            relevant_chunks = await self.vector_store.search_similar(
                query_embedding=query_embedding,
                limit=5,
                job_name=job_name,
                build_number=build_number,
            )
            log_chunks_text = "\n\n".join(
                f"[{c.get('stage', '')}] {c.get('chunk_text', '')[:1000]}"
                for c in relevant_chunks
            )

            historical = await self.vector_store.search_historical(
                query_embedding=query_embedding, limit=3
            )
            historical_text = "\n".join(
                f"- {h.get('root_cause', '')} -> {h.get('resolution', '')}"
                for h in historical
            )

        context_prompt = CHAT_CONTEXT_PROMPT.format(
            job_name=job_name or "N/A",
            build_number=build_number or "N/A",
            log_chunks=log_chunks_text or "No log context available.",
            historical_incidents=historical_text or "None.",
            question=message,
        )

        messages = [SystemMessage(content=CHAT_SYSTEM_PROMPT)]
        if history:
            for h in history[-10:]:  # Last 10 messages
                if h["role"] == "user":
                    messages.append(HumanMessage(content=h["content"]))
                else:
                    from langchain_core.messages import AIMessage
                    messages.append(AIMessage(content=h["content"]))

        messages.append(HumanMessage(content=context_prompt))

        response = await self.llm.ainvoke(messages)

        return ChatResponse(
            response=response.content,
            session_id="",  # Set by caller
            sources=[
                f"{job_name}#{build_number}" if job_name else "general"
            ],
        )
