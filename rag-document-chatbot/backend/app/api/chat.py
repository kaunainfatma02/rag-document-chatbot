"""/api/chat endpoints."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse

from app.api.deps import get_container, rate_limit
from app.core.container import Container
from app.schemas.api import (
    ChatRequest,
    ChatResponse,
    ClearHistoryOut,
    ConversationOut,
    ErrorResponse,
    HistoryOut,
)

router = APIRouter(prefix="/api/chat", tags=["chat"])


@router.post(
    "",
    response_model=ChatResponse,
    responses={404: {"model": ErrorResponse}, 429: {"model": ErrorResponse}, 502: {"model": ErrorResponse}},
    dependencies=[Depends(rate_limit("chat"))],
    summary="Ask a question; answer is grounded in retrieved document chunks with citations",
)
def chat(body: ChatRequest, c: Container = Depends(get_container)) -> ChatResponse:
    result = c.chat.ask(
        body.question, conversation_id=body.conversation_id, document_ids=body.document_ids, top_k=body.top_k
    )
    return ChatResponse.model_validate(result)


@router.post(
    "/stream",
    dependencies=[Depends(rate_limit("chat"))],
    summary="Same as POST /api/chat but streams Server-Sent Events (meta, token, done, error)",
    response_class=StreamingResponse,
)
def chat_stream(body: ChatRequest, c: Container = Depends(get_container)) -> StreamingResponse:
    events = c.chat.ask_stream(
        body.question, conversation_id=body.conversation_id, document_ids=body.document_ids, top_k=body.top_k
    )
    first = next(events)  # run validation (e.g. unknown conversation -> 404) before streaming starts

    def gen():
        yield first
        yield from events

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/conversations", response_model=list[ConversationOut], summary="List conversations")
def conversations(c: Container = Depends(get_container)) -> list[ConversationOut]:
    return [ConversationOut.model_validate(r) for r in c.chat.list_conversations()]


@router.get("/history", response_model=HistoryOut, responses={404: {"model": ErrorResponse}},
            summary="Messages of a conversation (latest conversation if no id is given)")
def history(
    conversation_id: UUID | None = Query(None), c: Container = Depends(get_container)
) -> HistoryOut:
    convo, messages = c.chat.history(conversation_id)
    return HistoryOut.model_validate({"conversation": convo, "messages": messages})


@router.delete("/history", response_model=ClearHistoryOut, responses={404: {"model": ErrorResponse}},
               summary="Delete one conversation (conversation_id) or all chat history")
def clear_history(
    conversation_id: UUID | None = Query(None), c: Container = Depends(get_container)
) -> ClearHistoryOut:
    return ClearHistoryOut(deleted_conversations=c.chat.clear(conversation_id))
