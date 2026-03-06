"""Conversational debugging interface with persistent sessions."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from src.api.auth import User, get_current_user
from src.models.schemas import ChatRequest, ChatResponse

router = APIRouter(prefix="/chat", tags=["chat"])


@router.post("/", response_model=ChatResponse)
async def chat(
    request: ChatRequest,
    user: User = Depends(get_current_user),
):
    """Conversational debugging with RAG context and persistent sessions."""
    from src.ai.engine import DiagnosisEngine
    from src.vectordb.pgvector import PgVectorStore

    engine = DiagnosisEngine()
    store = PgVectorStore()

    history = await store.get_chat_history(request.session_id)
    history.append({"role": "user", "content": request.message})

    response = await engine.chat(
        message=request.message,
        job_name=request.job_name,
        build_number=request.build_number,
        history=history,
    )
    response.session_id = request.session_id

    history.append({"role": "assistant", "content": response.response})
    await store.save_chat_history(request.session_id, history)

    return response


@router.delete("/{session_id}")
async def clear_session(
    session_id: str,
    user: User = Depends(get_current_user),
):
    """Clear a chat session."""
    from src.vectordb.pgvector import PgVectorStore

    store = PgVectorStore()
    await store.delete_chat_session(session_id)
    return {"status": "cleared"}
