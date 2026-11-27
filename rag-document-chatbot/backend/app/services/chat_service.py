"""Chat orchestration: conversations, history, and RAG answers (blocking + streaming)."""

from __future__ import annotations

import json
import logging
from collections.abc import Iterator
from typing import Any
from uuid import UUID

from app.core.config import Settings
from app.core.exceptions import AppError, NotFound
from app.database.connection import Database
from app.database.repositories import ConversationRepository, MessageRepository
from app.rag.pipeline import RagPipeline, finalize_answer
from app.core.config import FALLBACK_ANSWER

logger = logging.getLogger(__name__)


def _title_from(question: str) -> str:
    q = " ".join(question.split())
    return q if len(q) <= 60 else q[:57].rstrip() + "…"


class ChatService:
    def __init__(self, *, db: Database, pipeline: RagPipeline, settings: Settings) -> None:
        self.db = db
        self.pipeline = pipeline
        self.settings = settings
        self.conversations = ConversationRepository()
        self.messages = MessageRepository()

    # ---------------------------------------------------------------- helpers
    def _start_turn(self, question: str, conversation_id: UUID | None) -> tuple[dict, dict, list[dict]]:
        """Create/validate the conversation, store the user message, return recent history."""
        with self.db.connection() as conn:
            if conversation_id:
                convo = self.conversations.get(conn, conversation_id)
                if convo is None:
                    raise NotFound("Conversation not found")
            else:
                convo = self.conversations.create(conn, _title_from(question))
            history = self.messages.recent(conn, convo["id"], self.settings.chat_history_turns * 2)
            user_msg = self.messages.add(conn, convo["id"], "user", question)
        return convo, user_msg, history

    def _save_answer(self, conversation_id: UUID, content: str, sources: list[dict]) -> dict:
        with self.db.connection() as conn:
            msg = self.messages.add(conn, conversation_id, "assistant", content, sources)
            self.conversations.touch(conn, conversation_id)
        return msg

    # -------------------------------------------------------------------- ask
    def ask(
        self,
        question: str,
        *,
        conversation_id: UUID | None = None,
        document_ids: list[UUID] | None = None,
        top_k: int | None = None,
    ) -> dict[str, Any]:
        convo, user_msg, history = self._start_turn(question, conversation_id)
        result = self.pipeline.answer(question, top_k=top_k, document_ids=document_ids, history=history)
        sources = [s.to_dict() for s in result.sources]
        assistant = self._save_answer(convo["id"], result.content, sources)
        return {
            "conversation_id": convo["id"],
            "user_message": user_msg,
            "message": assistant,
            "found": result.found,
            "retrieved_chunks": result.retrieved,
        }

    def ask_stream(
        self,
        question: str,
        *,
        conversation_id: UUID | None = None,
        document_ids: list[UUID] | None = None,
        top_k: int | None = None,
    ) -> Iterator[str]:
        """Server-Sent Events: meta -> token* -> done (or error)."""
        def sse(event: str, data: dict) -> str:
            return f"event: {event}\ndata: {json.dumps(data, default=str)}\n\n"

        convo, user_msg, history = self._start_turn(question, conversation_id)
        yield sse("meta", {"conversation_id": convo["id"], "user_message": user_msg})
        try:
            prepared = self.pipeline.prepare(question, top_k=top_k, document_ids=document_ids, history=history)
            if prepared.context is None:
                yield sse("token", {"text": FALLBACK_ANSWER})
                msg = self._save_answer(convo["id"], FALLBACK_ANSWER, [])
                yield sse("done", {"message": msg, "found": False, "retrieved_chunks": 0})
                return
            parts: list[str] = []
            for piece in self.pipeline.stream_answer(prepared):
                parts.append(piece)
                yield sse("token", {"text": piece})
            result = finalize_answer("".join(parts), prepared.context)
            sources = [s.to_dict() for s in result.sources]
            msg = self._save_answer(convo["id"], result.content, sources)
            yield sse("done", {"message": msg, "found": result.found, "retrieved_chunks": result.retrieved})
        except Exception as exc:
            logger.exception("Streaming answer failed")
            message = exc.message if isinstance(exc, AppError) else "The answer could not be generated."
            yield sse("error", {"message": message})

    # ---------------------------------------------------------------- history
    def list_conversations(self) -> list[dict]:
        with self.db.connection() as conn:
            return self.conversations.list(conn)

    def history(self, conversation_id: UUID | None) -> tuple[dict | None, list[dict]]:
        with self.db.connection() as conn:
            convo = (
                self.conversations.get(conn, conversation_id) if conversation_id else self.conversations.latest(conn)
            )
            if conversation_id and convo is None:
                raise NotFound("Conversation not found")
            if convo is None:
                return None, []
            return convo, self.messages.list(conn, convo["id"])

    def clear(self, conversation_id: UUID | None) -> int:
        with self.db.connection() as conn:
            if conversation_id:
                if not self.conversations.delete(conn, conversation_id):
                    raise NotFound("Conversation not found")
                return 1
            return self.conversations.delete_all(conn)
