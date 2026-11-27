"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { ExternalLink, FileText, RotateCcw, Search, Trash2, Upload } from "lucide-react";
import { toast } from "sonner";
import { StatusBadge } from "@/components/documents/StatusBadge";
import { Button, Card, EmptyState, Input, PageHeader, Skeleton } from "@/components/ui/primitives";
import { useDocuments } from "@/hooks/useDocuments";
import { formatBytes, timeAgo } from "@/lib/utils";
import { api, openDocumentAtPage } from "@/services/api";
import type { DocumentItem } from "@/types";

export default function DocumentsPage() {
  const [query, setQuery] = useState("");
  const [search, setSearch] = useState("");
  useEffect(() => {
    const t = setTimeout(() => setSearch(query.trim()), 250);
    return () => clearTimeout(t);
  }, [query]);
  const { documents, loading, error, refresh, setDocuments } = useDocuments(search);
  const [busy, setBusy] = useState<string | null>(null);

  async function remove(doc: DocumentItem) {
    if (!confirm(`Delete "${doc.file_name}"? Its chunks, embeddings and stored PDF will be removed.`)) return;
    setBusy(doc.id);
    try {
      await api.deleteDocument(doc.id);
      setDocuments((ds) => ds.filter((d) => d.id !== doc.id));
      toast.success(`Deleted ${doc.file_name}`);
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setBusy(null);
    }
  }

  async function reprocess(doc: DocumentItem) {
    setBusy(doc.id);
    try {
      const updated = await api.reprocessDocument(doc.id);
      setDocuments((ds) => ds.map((d) => (d.id === doc.id ? updated : d)));
      toast.success(`Reprocessing ${doc.file_name}`);
      refresh();
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setBusy(null);
    }
  }

  async function open(doc: DocumentItem) {
    try {
      await openDocumentAtPage(doc.id);
    } catch (e) {
      toast.error((e as Error).message);
    }
  }

  return (
    <div className="mx-auto max-w-6xl px-4 py-8 sm:px-8">
      <PageHeader
        title="My Documents"
        description="Every PDF you've uploaded, with its indexing status."
        actions={<Link href="/upload"><Button variant="primary" size="sm"><Upload className="h-4 w-4" />Upload</Button></Link>}
      />

      <div className="relative mb-4 max-w-sm">
        <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-subtle" />
        <Input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search by file name…" className="pl-9" aria-label="Search documents" />
      </div>

      <Card className="overflow-hidden">
        {error && <div className="border-b border-line bg-danger-soft px-5 py-3 text-sm text-danger">{error}</div>}
        {loading ? (
          <div className="space-y-3 p-5">{Array.from({ length: 5 }).map((_, i) => <Skeleton key={i} className="h-11 w-full" />)}</div>
        ) : documents.length === 0 ? (
          <EmptyState
            icon={<FileText className="h-5 w-5" />}
            title={search ? "No matching documents" : "Your library is empty"}
            description={search ? `Nothing matches “${search}”.` : "Upload PDFs and they'll appear here once processed."}
            action={!search && <Link href="/upload"><Button variant="primary" size="sm"><Upload className="h-4 w-4" />Upload PDFs</Button></Link>}
          />
        ) : (
          <div className="overflow-x-auto scrollbar-thin">
            <table className="w-full min-w-[720px] text-sm">
              <thead>
                <tr className="border-b border-line text-left text-[12px] font-medium text-subtle">
                  <th className="px-5 py-2.5 font-medium">Name</th>
                  <th className="px-3 py-2.5 font-medium">Status</th>
                  <th className="px-3 py-2.5 font-medium text-right">Pages</th>
                  <th className="px-3 py-2.5 font-medium text-right">Chunks</th>
                  <th className="px-3 py-2.5 font-medium text-right">Size</th>
                  <th className="px-3 py-2.5 font-medium">Uploaded</th>
                  <th className="px-5 py-2.5" />
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {documents.map((d) => (
                  <tr key={d.id} className="group transition-colors hover:bg-surface-2/60">
                    <td className="max-w-[280px] px-5 py-3">
                      <Link href={`/documents/${d.id}`} className="flex items-center gap-2.5">
                        <FileText className="h-4 w-4 shrink-0 text-subtle" />
                        <span className="truncate font-medium text-ink hover:underline">{d.file_name}</span>
                      </Link>
                      {d.status === "failed" && d.error_message && (
                        <p className="mt-1 truncate pl-6.5 text-xs text-danger" title={d.error_message}>{d.error_message}</p>
                      )}
                    </td>
                    <td className="px-3 py-3"><StatusBadge status={d.status} /></td>
                    <td className="px-3 py-3 text-right tabular-nums text-muted">{d.total_pages || "–"}</td>
                    <td className="px-3 py-3 text-right tabular-nums text-muted">{d.total_chunks || "–"}</td>
                    <td className="px-3 py-3 text-right tabular-nums text-muted">{formatBytes(d.file_size)}</td>
                    <td className="px-3 py-3 text-muted">{timeAgo(d.created_at)}</td>
                    <td className="px-5 py-3">
                      <div className="flex justify-end gap-1">
                        {d.status === "failed" && (
                          <Button size="sm" variant="secondary" onClick={() => reprocess(d)} loading={busy === d.id}>
                            <RotateCcw className="h-3.5 w-3.5" />Retry
                          </Button>
                        )}
                        <Button size="icon" variant="ghost" onClick={() => open(d)} title="Open PDF" aria-label={`Open ${d.file_name}`}>
                          <ExternalLink className="h-4 w-4" />
                        </Button>
                        <Button size="icon" variant="ghost" onClick={() => remove(d)} disabled={busy === d.id} title="Delete" aria-label={`Delete ${d.file_name}`} className="hover:text-danger">
                          <Trash2 className="h-4 w-4" />
                        </Button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
}
