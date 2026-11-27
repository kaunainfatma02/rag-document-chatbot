"use client";

import Link from "next/link";
import { Suspense, useCallback, useEffect, useRef, useState } from "react";
import { useSearchParams } from "next/navigation";
import { AlertTriangle, ArrowUp, Copy, MessageSquarePlus, Sparkles, Square, Trash2, Upload, User } from "lucide-react";
import { toast } from "sonner";
import { DocumentFilter } from "@/components/chat/DocumentFilter";
import { MessageContent } from "@/components/chat/MessageContent";
import { SourceList } from "@/components/chat/SourceList";
import { Button, EmptyState, Skeleton } from "@/components/ui/primitives";
import { useChat } from "@/hooks/useChat";
import { useDocuments } from "@/hooks/useDocuments";
import { usePreferences } from "@/lib/preferences";
import { cn, timeAgo } from "@/lib/utils";
import { api, openDocumentAtPage } from "@/services/api";
import type { Conversation, Source } from "@/types";

const GENERIC_SUGGESTIONS = [
  "Summarize the key points of the uploaded documents.",
  "What are the eligibility criteria mentioned in the document?",
  "What deadlines or important dates are mentioned?",
  "List any amounts, fees or allowances that are specified.",
];

function ThinkingDots() {
  return (
    <div className="flex items-center gap-1.5 py-1 text-[13px] text-muted" aria-live="polite">
      <span className="flex gap-1">
        {[0, 1, 2].map((i) => (
          <span key={i} className="h-1.5 w-1.5 animate-bounce rounded-full bg-subtle" style={{ animationDelay: `${i * 120}ms` }} />
        ))}
      </span>
      Searching your documents…
    </div>
  );
}

function ChatScreen() {
  const params = useSearchParams();
  const { documents, loading: docsLoading } = useDocuments();
  const { messages, conversationId, sending, send, stop, loadConversation } = useChat();
  const [prefs] = usePreferences();
  const [input, setInput] = useState("");
  const [selectedDocs, setSelectedDocs] = useState<string[]>([]);
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [loadingHistory, setLoadingHistory] = useState(true);
  const scrollRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);

  const refreshConversations = useCallback(() => api.conversations().then(setConversations).catch(() => {}), []);

  // Initial: restore the latest conversation, honour ?doc= filter
  useEffect(() => {
    const doc = params.get("doc");
    if (doc) setSelectedDocs([doc]);
    (async () => {
      try {
        const [list, latest] = await Promise.all([api.conversations(), doc ? null : api.history()]);
        setConversations(list);
        if (latest?.conversation) await loadConversation(latest.conversation.id);
      } catch (e) {
        toast.error((e as Error).message);
      } finally {
        setLoadingHistory(false);
      }
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Keep the newest message in view
  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: "smooth" });
  }, [messages]);

  const indexedCount = documents.filter((d) => d.status === "indexed").length;

  async function submit(text?: string) {
    const q = (text ?? input).trim();
    if (!q || sending) return;
    setInput("");
    const ok = await send(q, { documentIds: selectedDocs, topK: prefs.topK ?? undefined, stream: prefs.stream });
    if (!ok) toast.error("The answer could not be generated.");
    refreshConversations();
    inputRef.current?.focus();
  }

  async function clearConversation() {
    if (!conversationId) return;
    if (!confirm("Delete this conversation?")) return;
    try {
      await api.clearHistory(conversationId);
      await loadConversation(null);
      refreshConversations();
      toast.success("Conversation cleared");
    } catch (e) {
      toast.error((e as Error).message);
    }
  }

  const openSource = (s: Source) =>
    openDocumentAtPage(s.document_id, s.page_number).catch((e) => toast.error((e as Error).message));

  const suggestions = (() => {
    const named = documents.filter((d) => d.status === "indexed").slice(0, 2).map((d) => `Summarize ${d.file_name.replace(/\.pdf$/i, "").replace(/[_-]+/g, " ")}.`);
    return [...named, ...GENERIC_SUGGESTIONS].slice(0, 4);
  })();

  return (
    <div className="flex h-[calc(100dvh-3.5rem)] lg:h-dvh">
      {/* Conversation history (wide screens) */}
      <aside className="hidden w-64 shrink-0 flex-col border-r border-line xl:flex">
        <div className="p-3">
          <Button className="w-full justify-center" size="sm" onClick={() => loadConversation(null)}>
            <MessageSquarePlus className="h-4 w-4" />New chat
          </Button>
        </div>
        <div className="px-4 pb-1 text-[11px] font-semibold uppercase tracking-wider text-subtle">History</div>
        <div className="flex-1 overflow-y-auto px-2 pb-3 scrollbar-thin">
          {loadingHistory ? (
            <div className="space-y-2 p-2">{Array.from({ length: 4 }).map((_, i) => <Skeleton key={i} className="h-8 w-full" />)}</div>
          ) : conversations.length === 0 ? (
            <p className="px-2 py-2 text-[13px] text-subtle">No conversations yet.</p>
          ) : (
            conversations.map((c) => (
              <button
                key={c.id}
                onClick={() => loadConversation(c.id).catch((e) => toast.error(e.message))}
                className={cn(
                  "mb-0.5 block w-full rounded-lg px-2.5 py-2 text-left transition-colors",
                  c.id === conversationId ? "bg-surface border border-line shadow-card" : "border border-transparent hover:bg-surface-2",
                )}
              >
                <span className="block truncate text-[13px] font-medium text-ink">{c.title}</span>
                <span className="block text-[11px] text-subtle">{timeAgo(c.updated_at)} · {c.message_count} messages</span>
              </button>
            ))
          )}
        </div>
      </aside>

      <section className="flex min-w-0 flex-1 flex-col">
        {/* Header */}
        <header className="flex h-14 shrink-0 items-center justify-between gap-2 border-b border-line px-4 sm:px-6">
          <div className="min-w-0">
            <h1 className="truncate text-[15px] font-semibold text-ink">Chat with Documents</h1>
            <p className="hidden text-xs text-subtle sm:block">
              Answers come only from your {indexedCount} indexed document{indexedCount === 1 ? "" : "s"}, with page citations.
            </p>
          </div>
          <div className="flex shrink-0 items-center gap-1.5">
            <DocumentFilter documents={documents} selected={selectedDocs} onChange={setSelectedDocs} />
            <Button size="icon" variant="ghost" onClick={() => loadConversation(null)} title="New chat" aria-label="New chat" className="xl:hidden">
              <MessageSquarePlus className="h-4 w-4" />
            </Button>
            <Button size="icon" variant="ghost" onClick={clearConversation} disabled={!conversationId || sending} title="Clear conversation" aria-label="Clear conversation">
              <Trash2 className="h-4 w-4" />
            </Button>
          </div>
        </header>

        {/* Messages */}
        <div ref={scrollRef} className="flex-1 overflow-y-auto scrollbar-thin">
          <div className="mx-auto w-full max-w-3xl px-4 py-6 sm:px-6">
            {loadingHistory || docsLoading ? (
              <div className="space-y-4">
                <Skeleton className="ml-auto h-10 w-2/3" />
                <Skeleton className="h-24 w-full" />
              </div>
            ) : messages.length === 0 ? (
              indexedCount === 0 ? (
                <EmptyState
                  icon={<Upload className="h-5 w-5" />}
                  title="No indexed documents yet"
                  description="Upload a PDF first. Once it's indexed, you can ask questions about it here."
                  action={<Link href="/upload"><Button variant="primary" size="sm"><Upload className="h-4 w-4" />Upload PDFs</Button></Link>}
                />
              ) : (
                <div className="pt-8 text-center animate-fade-in sm:pt-16">
                  <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-accent-soft text-accent-text"><Sparkles className="h-6 w-6" /></div>
                  <h2 className="mt-4 text-lg font-semibold tracking-tight text-ink">What would you like to know?</h2>
                  <p className="mx-auto mt-1 max-w-md text-sm text-muted">
                    Ask anything about your documents. Every answer links back to the exact document and page it came from.
                  </p>
                  <div className="mx-auto mt-8 grid max-w-2xl gap-2 sm:grid-cols-2">
                    {suggestions.map((s) => (
                      <button
                        key={s}
                        onClick={() => submit(s)}
                        className="rounded-xl border border-line bg-surface px-4 py-3 text-left text-[13.5px] text-ink shadow-card transition-colors hover:border-accent/50 hover:bg-surface-2"
                      >
                        {s}
                      </button>
                    ))}
                  </div>
                </div>
              )
            ) : (
              <div className="space-y-6">
                {messages.map((m) =>
                  m.role === "user" ? (
                    <div key={m.id} className="flex justify-end gap-3 animate-fade-in">
                      <div className="max-w-[85%] whitespace-pre-wrap rounded-2xl rounded-br-md bg-ink px-4 py-2.5 text-[14.5px] text-bg">{m.content}</div>
                      <div className="hidden h-7 w-7 shrink-0 items-center justify-center rounded-full bg-surface-2 text-muted sm:flex"><User className="h-3.5 w-3.5" /></div>
                    </div>
                  ) : (
                    <div key={m.id} className="flex gap-3 animate-fade-in">
                      <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-accent text-white dark:text-[#06201d]"><Sparkles className="h-3.5 w-3.5" /></div>
                      <div className="min-w-0 flex-1">
                        <div className="mb-1 flex items-center gap-2 text-[12px]">
                          <span className="font-semibold text-ink">DocuMind AI</span>
                          <span className="rounded bg-surface-2 px-1.5 py-px text-[10.5px] font-medium uppercase tracking-wide text-subtle">AI-generated</span>
                        </div>
                        {m.error ? (
                          <div className="flex items-start gap-2 rounded-xl border border-danger/20 bg-danger-soft px-3.5 py-2.5 text-sm text-danger">
                            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />{m.content}
                          </div>
                        ) : m.pending && !m.content ? (
                          <ThinkingDots />
                        ) : (
                          <>
                            <MessageContent text={m.content} sources={m.sources} onCite={openSource} />
                            {m.pending && <span className="ml-0.5 inline-block h-4 w-1.5 animate-pulse bg-accent align-middle" />}
                            {!m.pending && <SourceList sources={m.sources} onOpen={openSource} />}
                            {!m.pending && (
                              <button
                                onClick={() => navigator.clipboard.writeText(m.content.replace(/\[S\d+\]/g, "")).then(() => toast.success("Copied"))}
                                className="mt-2 inline-flex items-center gap-1 rounded-md px-1.5 py-1 text-[12px] text-subtle hover:bg-surface-2 hover:text-ink"
                              >
                                <Copy className="h-3 w-3" />Copy
                              </button>
                            )}
                          </>
                        )}
                      </div>
                    </div>
                  ),
                )}
              </div>
            )}
          </div>
        </div>

        {/* Composer */}
        <div className="shrink-0 border-t border-line bg-bg/80 px-4 py-3 backdrop-blur sm:px-6">
          <form
            onSubmit={(e) => { e.preventDefault(); submit(); }}
            className="mx-auto flex max-w-3xl items-end gap-2 rounded-2xl border border-line bg-surface p-2 shadow-card focus-within:border-accent/60"
          >
            <textarea
              ref={inputRef}
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                  e.preventDefault();
                  submit();
                }
              }}
              rows={1}
              maxLength={2000}
              placeholder={indexedCount ? "Ask a question about your documents…" : "Upload a document to start chatting"}
              disabled={indexedCount === 0 && !messages.length}
              className="max-h-40 min-h-[36px] flex-1 resize-none bg-transparent px-2 py-1.5 text-[14.5px] text-ink placeholder:text-subtle focus:outline-none focus-visible:shadow-none field-sizing-content"
              aria-label="Your question"
            />
            {sending ? (
              <Button type="button" size="icon" variant="secondary" onClick={stop} aria-label="Stop generating" className="h-9 w-9 rounded-xl">
                <Square className="h-3.5 w-3.5 fill-current" />
              </Button>
            ) : (
              <Button type="submit" size="icon" variant="primary" disabled={!input.trim()} aria-label="Send" className="h-9 w-9 rounded-xl">
                <ArrowUp className="h-4 w-4" />
              </Button>
            )}
          </form>
          <p className="mx-auto mt-1.5 max-w-3xl text-center text-[11px] text-subtle">
            Answers are generated from retrieved passages only. Verify important details using the cited pages.
          </p>
        </div>
      </section>
    </div>
  );
}

export default function ChatPage() {
  return (
    <Suspense fallback={<div className="p-8"><Skeleton className="h-8 w-48" /></div>}>
      <ChatScreen />
    </Suspense>
  );
}
