"use client";

import { useCallback, useRef, useState } from "react";
import { api, streamChat, type ChatRequestBody } from "@/services/api";
import type { ChatMessage } from "@/types";

const tempId = () => `tmp-${crypto.randomUUID()}`;

export function useChat() {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [sending, setSending] = useState(false);
  const abortRef = useRef<AbortController | null>(null);

  const loadConversation = useCallback(async (id: string | null) => {
    abortRef.current?.abort();
    setConversationId(id);
    if (!id) {
      setMessages([]);
      return;
    }
    const h = await api.history(id);
    setMessages(h.messages);
  }, []);

  const send = useCallback(
    async (question: string, opts: { documentIds?: string[]; topK?: number; stream?: boolean } = {}) => {
      const userId = tempId();
      const botId = tempId();
      const now = new Date().toISOString();
      setMessages((m) => [
        ...m,
        { id: userId, conversation_id: conversationId ?? "", role: "user", content: question, sources: [], created_at: now },
        { id: botId, conversation_id: conversationId ?? "", role: "assistant", content: "", sources: [], created_at: now, pending: true },
      ]);
      setSending(true);
      const body: ChatRequestBody = {
        question,
        conversation_id: conversationId,
        document_ids: opts.documentIds?.length ? opts.documentIds : null,
        top_k: opts.topK ?? null,
      };
      const replace = (id: string, msg: Partial<ChatMessage>) =>
        setMessages((m) => m.map((x) => (x.id === id ? { ...x, ...msg } : x)));

      try {
        if (opts.stream === false) {
          const res = await api.ask(body);
          setConversationId(res.conversation_id);
          replace(userId, res.user_message);
          replace(botId, { ...res.message, pending: false });
        } else {
          const controller = new AbortController();
          abortRef.current = controller;
          await streamChat(
            body,
            {
              onMeta: ({ conversation_id, user_message }) => {
                setConversationId(conversation_id);
                replace(userId, user_message);
              },
              onToken: (t) => setMessages((m) => m.map((x) => (x.id === botId ? { ...x, content: x.content + t } : x))),
              onDone: ({ message }) => replace(botId, { ...message, pending: false }),
            },
            controller.signal,
          );
        }
        return true;
      } catch (e) {
        if ((e as Error).name === "AbortError") {
          setMessages((m) => m.map((x) => (x.id === botId ? { ...x, pending: false, content: x.content || "Stopped." } : x)));
          return false;
        }
        replace(botId, { content: (e as Error).message, pending: false, error: true });
        return false;
      } finally {
        setSending(false);
      }
    },
    [conversationId],
  );

  const stop = useCallback(() => abortRef.current?.abort(), []);

  return { messages, conversationId, sending, send, stop, loadConversation, setMessages };
}
