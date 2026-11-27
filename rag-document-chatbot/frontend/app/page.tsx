"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { ArrowRight, Database, FileCheck2, FileText, HardDrive, MessageSquareText, MessagesSquare, Upload } from "lucide-react";
import { StatusBadge } from "@/components/documents/StatusBadge";
import { Button, Card, EmptyState, PageHeader, Skeleton } from "@/components/ui/primitives";
import { formatBytes, timeAgo } from "@/lib/utils";
import { api } from "@/services/api";
import type { Health, Stats } from "@/types";

const CHECK_LABELS: Record<string, string> = { database: "Database", storage: "Storage", embeddings: "Embeddings", llm: "LLM" };

function StatCard({ label, value, icon, hint }: { label: string; value: string | number; icon: React.ReactNode; hint?: string }) {
  return (
    <Card className="p-4">
      <div className="flex items-center justify-between text-muted">
        <span className="text-[12.5px] font-medium">{label}</span>
        <span className="text-subtle">{icon}</span>
      </div>
      <div className="mt-3 text-[26px] font-semibold tracking-tight text-ink tabular-nums">{value}</div>
      {hint && <div className="mt-0.5 text-xs text-subtle">{hint}</div>}
    </Card>
  );
}

export default function DashboardPage() {
  const [stats, setStats] = useState<Stats | null>(null);
  const [health, setHealth] = useState<Health | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [s, h] = await Promise.all([api.stats(), api.health().catch(() => null)]);
      setStats(s);
      setHealth(h);
      setError(null);
      return s;
    } catch (e) {
      setError((e as Error).message);
      return null;
    }
  }, []);

  useEffect(() => {
    let t: ReturnType<typeof setTimeout>;
    const tick = async () => {
      const s = await load();
      t = setTimeout(tick, s && s.processing_documents > 0 ? 2500 : 20000);
    };
    tick();
    return () => clearTimeout(t);
  }, [load]);

  const total = stats?.total_documents ?? 0;
  const pct = (n: number) => (total ? `${(n / total) * 100}%` : "0%");

  return (
    <div className="mx-auto max-w-6xl px-4 py-8 sm:px-8">
      <PageHeader
        title="Dashboard"
        description="Overview of your document library and assistant activity."
        actions={
          <>
            <Link href="/upload"><Button size="sm"><Upload className="h-4 w-4" />Upload</Button></Link>
            <Link href="/chat"><Button size="sm" variant="primary"><MessageSquareText className="h-4 w-4" />Ask a question</Button></Link>
          </>
        }
      />

      {error && (
        <Card className="mb-6 border-danger/30 bg-danger-soft p-4 text-sm text-danger">{error}</Card>
      )}

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        {stats ? (
          <>
            <StatCard label="Uploaded documents" value={stats.total_documents} icon={<FileText className="h-4 w-4" />} hint={stats.failed_documents ? `${stats.failed_documents} failed` : `${stats.processing_documents} processing`} />
            <StatCard label="Indexed documents" value={stats.indexed_documents} icon={<FileCheck2 className="h-4 w-4" />} hint={`${stats.total_chunks.toLocaleString()} searchable chunks`} />
            <StatCard label="Questions asked" value={stats.total_questions} icon={<MessagesSquare className="h-4 w-4" />} hint={`${stats.total_conversations} conversations`} />
            <StatCard label="Storage used" value={formatBytes(stats.storage_bytes)} icon={<HardDrive className="h-4 w-4" />} hint="Supabase Storage" />
          </>
        ) : (
          Array.from({ length: 4 }).map((_, i) => (
            <Card key={i} className="p-4"><Skeleton className="h-3 w-24" /><Skeleton className="mt-4 h-7 w-16" /><Skeleton className="mt-2 h-3 w-28" /></Card>
          ))
        )}
      </div>

      <div className="mt-6 grid gap-6 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <div className="flex items-center justify-between border-b border-line px-5 py-3.5">
            <h2 className="text-sm font-semibold text-ink">Recent uploads</h2>
            <Link href="/documents" className="flex items-center gap-1 text-[13px] text-muted hover:text-ink">
              View all <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          </div>
          {!stats ? (
            <div className="space-y-3 p-5">{Array.from({ length: 4 }).map((_, i) => <Skeleton key={i} className="h-9 w-full" />)}</div>
          ) : stats.recent_documents.length === 0 ? (
            <EmptyState
              icon={<FileText className="h-5 w-5" />}
              title="No documents yet"
              description="Upload a PDF to start asking questions about it."
              action={<Link href="/upload"><Button variant="primary" size="sm"><Upload className="h-4 w-4" />Upload PDFs</Button></Link>}
            />
          ) : (
            <ul className="divide-y divide-line">
              {stats.recent_documents.map((d) => (
                <li key={d.id}>
                  <Link href={`/documents/${d.id}`} className="flex items-center gap-3 px-5 py-3 transition-colors hover:bg-surface-2">
                    <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-surface-2 text-muted"><FileText className="h-4 w-4" /></div>
                    <div className="min-w-0 flex-1">
                      <div className="truncate text-sm font-medium text-ink">{d.file_name}</div>
                      <div className="text-xs text-subtle">
                        {formatBytes(d.file_size)} · {d.total_pages ? `${d.total_pages} pages · ` : ""}{timeAgo(d.created_at)}
                      </div>
                    </div>
                    <StatusBadge status={d.status} />
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </Card>

        <div className="flex flex-col gap-6">
          <Card className="p-5">
            <h2 className="text-sm font-semibold text-ink">Processing status</h2>
            {stats ? (
              <>
                <div className="mt-4 flex h-2 overflow-hidden rounded-full bg-surface-2">
                  <div className="bg-success" style={{ width: pct(stats.indexed_documents) }} />
                  <div className="bg-warning" style={{ width: pct(stats.processing_documents) }} />
                  <div className="bg-danger" style={{ width: pct(stats.failed_documents) }} />
                </div>
                <dl className="mt-4 space-y-2 text-[13px]">
                  {[
                    ["Indexed", stats.indexed_documents, "bg-success"],
                    ["Processing", stats.processing_documents, "bg-warning"],
                    ["Failed", stats.failed_documents, "bg-danger"],
                  ].map(([label, n, color]) => (
                    <div key={label as string} className="flex items-center justify-between">
                      <dt className="flex items-center gap-2 text-muted"><span className={`h-2 w-2 rounded-full ${color}`} />{label}</dt>
                      <dd className="font-medium tabular-nums text-ink">{n}</dd>
                    </div>
                  ))}
                </dl>
              </>
            ) : (
              <Skeleton className="mt-4 h-24 w-full" />
            )}
          </Card>

          <Card className="p-5">
            <h2 className="flex items-center gap-2 text-sm font-semibold text-ink"><Database className="h-4 w-4 text-subtle" />System</h2>
            {health ? (
              <dl className="mt-3 space-y-1.5 text-[13px]">
                {Object.entries(health.checks).filter(([k]) => k !== "tokenizer").map(([k, v]) => (
                  <div key={k} className="flex items-center justify-between">
                    <dt className="text-muted">{CHECK_LABELS[k] ?? k}</dt>
                    <dd className={v === "ok" || v === "configured" ? "text-success" : "text-danger"}>{v.replace("_", " ")}</dd>
                  </div>
                ))}
                <div className="flex items-center justify-between pt-1">
                  <dt className="text-muted">Model</dt>
                  <dd className="text-ink">{String(health.config.llm_model)}</dd>
                </div>
              </dl>
            ) : (
              <p className="mt-3 text-[13px] text-muted">{error ? "Backend unreachable" : "Checking…"}</p>
            )}
          </Card>
        </div>
      </div>
    </div>
  );
}
