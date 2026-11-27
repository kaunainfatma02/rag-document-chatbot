"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { AlertCircle, CheckCircle2, FileText, Loader2, MessageSquareText, UploadCloud, X } from "lucide-react";
import { toast } from "sonner";
import { StatusBadge } from "@/components/documents/StatusBadge";
import { Button, Card, PageHeader } from "@/components/ui/primitives";
import { cn, formatBytes, MAX_UPLOAD_MB } from "@/lib/utils";
import { api, ApiError, uploadDocument } from "@/services/api";
import type { DocumentStatus } from "@/types";

type Phase = "queued" | "uploading" | "done" | "error" | "duplicate";

interface Item {
  key: string;
  file: File;
  phase: Phase;
  progress: number;
  error?: string;
  documentId?: string;
  status?: DocumentStatus;
  chunks?: number;
}

const CONCURRENCY = 3;

function validate(file: File): string | null {
  const isPdf = file.name.toLowerCase().endsWith(".pdf") && (file.type === "application/pdf" || file.type === "");
  if (!isPdf) return "Only PDF files are supported";
  if (file.size === 0) return "File is empty";
  if (file.size > MAX_UPLOAD_MB * 1024 * 1024) return `Larger than ${MAX_UPLOAD_MB} MB`;
  return null;
}

export default function UploadPage() {
  const [items, setItems] = useState<Item[]>([]);
  const [dragging, setDragging] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);
  const active = useRef(0);

  const patch = useCallback((key: string, p: Partial<Item>) => {
    setItems((xs) => xs.map((x) => (x.key === key ? { ...x, ...p } : x)));
  }, []);

  const addFiles = (files: FileList | File[]) => {
    const next: Item[] = [];
    for (const file of Array.from(files)) {
      const err = validate(file);
      next.push({ key: `${file.name}-${file.size}-${crypto.randomUUID()}`, file, phase: err ? "error" : "queued", progress: 0, error: err ?? undefined });
      if (err) toast.error(`${file.name}: ${err}`);
    }
    setItems((xs) => [...next, ...xs]);
  };

  // Upload queue: at most CONCURRENCY uploads at a time
  useEffect(() => {
    const queued = items.filter((i) => i.phase === "queued");
    for (const item of queued) {
      if (active.current >= CONCURRENCY) break;
      active.current++;
      patch(item.key, { phase: "uploading" });
      uploadDocument(item.file, (progress) => patch(item.key, { progress }))
        .then((doc) => {
          patch(item.key, { phase: "done", progress: 100, documentId: doc.id, status: doc.status });
        })
        .catch((e: ApiError) => {
          if (e.code === "duplicate_document") {
            patch(item.key, { phase: "duplicate", error: e.message, documentId: e.details?.existing_document_id as string });
            toast.warning(`${item.file.name} is already in your library`);
          } else {
            patch(item.key, { phase: "error", error: e.message });
            toast.error(`${item.file.name}: ${e.message}`);
          }
        })
        .finally(() => {
          active.current--;
          setItems((xs) => [...xs]); // nudge the queue
        });
    }
  }, [items, patch]);

  // Poll processing status for uploaded documents until indexed / failed
  const pending = items.filter((i) => i.phase === "done" && (i.status === "uploaded" || i.status === "processing"));
  const pendingKey = pending.map((p) => p.documentId).join(",");
  useEffect(() => {
    if (!pendingKey) return;
    const t = setInterval(async () => {
      for (const id of pendingKey.split(",")) {
        try {
          const d = await api.getDocument(id);
          setItems((xs) => xs.map((x) => (x.documentId === id ? { ...x, status: d.status, chunks: d.total_chunks, error: d.error_message ?? undefined } : x)));
          if (d.status === "indexed") toast.success(`${d.file_name} is ready (${d.total_chunks} chunks)`);
          if (d.status === "failed") toast.error(`${d.file_name} failed: ${d.error_message}`);
        } catch {
          /* transient */
        }
      }
    }, 2000);
    return () => clearInterval(t);
  }, [pendingKey]);

  const anyIndexed = items.some((i) => i.status === "indexed");

  return (
    <div className="mx-auto max-w-3xl px-4 py-8 sm:px-8">
      <PageHeader title="Upload Documents" description={`PDF only · up to ${MAX_UPLOAD_MB} MB each · multiple files supported`} />

      <div
        onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => { e.preventDefault(); setDragging(false); addFiles(e.dataTransfer.files); }}
        onClick={() => inputRef.current?.click()}
        role="button"
        tabIndex={0}
        onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && inputRef.current?.click()}
        className={cn(
          "flex cursor-pointer flex-col items-center justify-center rounded-2xl border-2 border-dashed px-6 py-14 text-center transition-colors",
          dragging ? "border-accent bg-accent-soft" : "border-line-strong bg-surface hover:border-accent/60 hover:bg-surface-2/50",
        )}
      >
        <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-accent-soft text-accent-text"><UploadCloud className="h-6 w-6" /></div>
        <p className="mt-4 text-[15px] font-medium text-ink">Drop PDFs here or <span className="text-accent-text underline underline-offset-2">browse</span></p>
        <p className="mt-1 text-sm text-muted">Text is extracted, split into page-aware chunks, embedded and indexed automatically.</p>
        <input ref={inputRef} type="file" accept="application/pdf,.pdf" multiple hidden onChange={(e) => { if (e.target.files) addFiles(e.target.files); e.target.value = ""; }} />
      </div>

      {items.length > 0 && (
        <Card className="mt-6 divide-y divide-line">
          {items.map((i) => (
            <div key={i.key} className="flex items-center gap-3 px-4 py-3 animate-fade-in">
              <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-surface-2 text-muted"><FileText className="h-4 w-4" /></div>
              <div className="min-w-0 flex-1">
                <div className="flex items-center justify-between gap-3">
                  <span className="truncate text-sm font-medium text-ink">{i.file.name}</span>
                  <span className="shrink-0 text-xs tabular-nums text-subtle">{formatBytes(i.file.size)}</span>
                </div>
                {i.phase === "uploading" || i.phase === "queued" ? (
                  <div className="mt-2 flex items-center gap-2">
                    <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-surface-2">
                      <div className="h-full rounded-full bg-accent transition-[width] duration-200" style={{ width: `${i.progress}%` }} />
                    </div>
                    <span className="w-9 text-right text-xs tabular-nums text-muted">{i.phase === "queued" ? "…" : `${i.progress}%`}</span>
                  </div>
                ) : (
                  <div className="mt-1 flex items-center gap-2 text-xs">
                    {i.phase === "done" && i.status && <StatusBadge status={i.status} />}
                    {i.phase === "done" && i.status === "indexed" && <span className="text-muted">{i.chunks} chunks indexed</span>}
                    {i.phase === "done" && i.status === "failed" && <span className="truncate text-danger">{i.error}</span>}
                    {i.phase === "duplicate" && (
                      <span className="text-warning">Already uploaded · <Link className="underline" href={`/documents/${i.documentId}`}>view</Link></span>
                    )}
                    {i.phase === "error" && <span className="flex items-center gap-1 text-danger"><AlertCircle className="h-3.5 w-3.5" />{i.error}</span>}
                  </div>
                )}
              </div>
              <div className="w-6 shrink-0 text-right">
                {i.phase === "uploading" && <Loader2 className="ml-auto h-4 w-4 animate-spin text-subtle" />}
                {i.phase === "done" && i.status === "indexed" && <CheckCircle2 className="ml-auto h-4 w-4 text-success" />}
                {(i.phase === "error" || i.phase === "duplicate") && (
                  <button onClick={() => setItems((xs) => xs.filter((x) => x.key !== i.key))} aria-label="Dismiss" className="text-subtle hover:text-ink"><X className="h-4 w-4" /></button>
                )}
              </div>
            </div>
          ))}
        </Card>
      )}

      {anyIndexed && (
        <div className="mt-6 flex justify-end">
          <Link href="/chat"><Button variant="primary"><MessageSquareText className="h-4 w-4" />Start asking questions</Button></Link>
        </div>
      )}
    </div>
  );
}
