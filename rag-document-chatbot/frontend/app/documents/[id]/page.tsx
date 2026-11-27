"use client";

import Link from "next/link";
import { use, useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { ArrowLeft, ExternalLink, FileText, MessageSquareText, RotateCcw, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { StatusBadge } from "@/components/documents/StatusBadge";
import { Button, Card, EmptyState, Skeleton } from "@/components/ui/primitives";
import { formatBytes, formatDate } from "@/lib/utils";
import { api, ApiError, openDocumentAtPage } from "@/services/api";
import type { DocumentDetail } from "@/types";

export default function DocumentDetailPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const router = useRouter();
  const [doc, setDoc] = useState<DocumentDetail | null>(null);
  const [notFound, setNotFound] = useState(false);
  const [busy, setBusy] = useState(false);
  const [expanded, setExpanded] = useState<number | null>(null);

  const load = useCallback(async () => {
    try {
      const d = await api.getDocument(id);
      setDoc(d);
      return d;
    } catch (e) {
      if (e instanceof ApiError && e.status === 404) setNotFound(true);
      else toast.error((e as Error).message);
      return null;
    }
  }, [id]);

  useEffect(() => {
    let t: ReturnType<typeof setTimeout>;
    const tick = async () => {
      const d = await load();
      if (d && (d.status === "uploaded" || d.status === "processing")) t = setTimeout(tick, 2000);
    };
    tick();
    return () => clearTimeout(t);
  }, [load]);

  if (notFound)
    return (
      <div className="mx-auto max-w-4xl px-4 py-8 sm:px-8">
        <EmptyState icon={<FileText className="h-5 w-5" />} title="Document not found" description="It may have been deleted."
          action={<Link href="/documents"><Button size="sm">Back to documents</Button></Link>} />
      </div>
    );

  async function reprocess() {
    setBusy(true);
    try {
      await api.reprocessDocument(id);
      toast.success("Reprocessing started");
      const d = await load();
      if (d) setTimeout(load, 1500);
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function remove() {
    if (!doc || !confirm(`Delete "${doc.file_name}"? This removes its chunks, embeddings and stored PDF.`)) return;
    setBusy(true);
    try {
      await api.deleteDocument(id);
      toast.success("Document deleted");
      router.push("/documents");
    } catch (e) {
      toast.error((e as Error).message);
      setBusy(false);
    }
  }

  const open = (page?: number) => openDocumentAtPage(id, page).catch((e) => toast.error((e as Error).message));

  return (
    <div className="mx-auto max-w-4xl px-4 py-8 sm:px-8">
      <Link href="/documents" className="mb-4 inline-flex items-center gap-1.5 text-[13px] text-muted hover:text-ink">
        <ArrowLeft className="h-3.5 w-3.5" />My Documents
      </Link>

      {!doc ? (
        <Card className="p-6"><Skeleton className="h-6 w-64" /><Skeleton className="mt-4 h-20 w-full" /></Card>
      ) : (
        <>
          <Card className="p-6">
            <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
              <div className="flex min-w-0 items-start gap-3">
                <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-accent-soft text-accent-text"><FileText className="h-5 w-5" /></div>
                <div className="min-w-0">
                  <h1 className="break-words text-lg font-semibold tracking-tight text-ink">{doc.file_name}</h1>
                  <div className="mt-1.5 flex flex-wrap items-center gap-2 text-[13px] text-muted">
                    <StatusBadge status={doc.status} />
                    <span>{formatBytes(doc.file_size)}</span>·<span>Uploaded {formatDate(doc.created_at)}</span>
                  </div>
                </div>
              </div>
              <div className="flex shrink-0 gap-2">
                {doc.status !== "processing" && (
                  <Button size="sm" onClick={reprocess} loading={busy}><RotateCcw className="h-3.5 w-3.5" />Reprocess</Button>
                )}
                <Button size="sm" onClick={() => open()}><ExternalLink className="h-3.5 w-3.5" />Open PDF</Button>
                <Button size="sm" variant="danger" onClick={remove} disabled={busy}><Trash2 className="h-3.5 w-3.5" />Delete</Button>
              </div>
            </div>

            {doc.status === "failed" && doc.error_message && (
              <div className="mt-4 rounded-lg border border-danger/20 bg-danger-soft px-4 py-3 text-sm text-danger">{doc.error_message}</div>
            )}

            <dl className="mt-6 grid grid-cols-2 gap-4 border-t border-line pt-5 sm:grid-cols-4">
              {[
                ["Pages", doc.total_pages || "–"],
                ["Indexed chunks", doc.total_chunks || "–"],
                ["Last updated", formatDate(doc.updated_at)],
                ["SHA-256", doc.file_hash.slice(0, 12) + "…"],
              ].map(([k, v]) => (
                <div key={k as string}>
                  <dt className="text-xs text-subtle">{k}</dt>
                  <dd className="mt-0.5 truncate text-sm font-medium text-ink" title={k === "SHA-256" ? doc.file_hash : undefined}>{v}</dd>
                </div>
              ))}
            </dl>

            {doc.status === "indexed" && (
              <Link href={`/chat?doc=${doc.id}`} className="mt-5 inline-block">
                <Button variant="primary" size="sm"><MessageSquareText className="h-4 w-4" />Chat with this document</Button>
              </Link>
            )}
          </Card>

          <h2 className="mb-3 mt-8 text-sm font-semibold text-ink">Indexed chunks <span className="font-normal text-subtle">({doc.chunks.length})</span></h2>
          {doc.chunks.length === 0 ? (
            <Card><EmptyState icon={<FileText className="h-5 w-5" />} title="No chunks yet" description={doc.status === "failed" ? "Processing failed. Fix the issue and reprocess." : "Chunks appear once processing finishes."} /></Card>
          ) : (
            <div className="space-y-2">
              {doc.chunks.map((c) => (
                <Card key={c.id} className="p-4">
                  <div className="flex items-center justify-between text-xs text-subtle">
                    <span>Chunk #{c.chunk_index} · {c.token_count} tokens</span>
                    <button onClick={() => open(c.page_number)} className="rounded-md px-1.5 py-0.5 font-medium text-accent-text hover:bg-accent-soft">Page {c.page_number}</button>
                  </div>
                  <p className={`mt-2 whitespace-pre-line text-[13px] leading-relaxed text-muted ${expanded === c.chunk_index ? "" : "line-clamp-3"}`}>{c.content}</p>
                  <button onClick={() => setExpanded(expanded === c.chunk_index ? null : c.chunk_index)} className="mt-1 text-xs text-subtle hover:text-ink">
                    {expanded === c.chunk_index ? "Show less" : "Show more"}
                  </button>
                </Card>
              ))}
            </div>
          )}
        </>
      )}
    </div>
  );
}
