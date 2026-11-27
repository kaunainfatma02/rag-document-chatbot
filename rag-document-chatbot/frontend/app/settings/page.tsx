"use client";

import { useEffect, useState } from "react";
import { Monitor, Moon, RefreshCw, Sun, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { Button, Card, PageHeader, Skeleton } from "@/components/ui/primitives";
import { useTheme, type Theme } from "@/hooks/useTheme";
import { usePreferences } from "@/lib/preferences";
import { API_URL, cn } from "@/lib/utils";
import { api } from "@/services/api";
import type { Health } from "@/types";

function Section({ title, description, children }: { title: string; description: string; children: React.ReactNode }) {
  return (
    <Card className="p-5 sm:p-6">
      <h2 className="text-sm font-semibold text-ink">{title}</h2>
      <p className="mt-0.5 text-[13px] text-muted">{description}</p>
      <div className="mt-4">{children}</div>
    </Card>
  );
}

const CONFIG_LABELS: Record<string, string> = {
  llm_provider: "LLM provider",
  llm_model: "LLM model",
  embedding_model: "Embedding model",
  embedding_dimensions: "Vector dimensions",
  chunk_size_tokens: "Chunk size (tokens)",
  chunk_overlap_tokens: "Chunk overlap (tokens)",
  retrieval_top_k: "Top-K retrieval",
  similarity_threshold: "Similarity threshold",
  max_context_tokens: "Max context tokens",
  max_upload_size_mb: "Max upload size (MB)",
};

export default function SettingsPage() {
  const { theme, setTheme } = useTheme();
  const [prefs, setPrefs] = usePreferences();
  const [health, setHealth] = useState<Health | null>(null);
  const [healthError, setHealthError] = useState<string | null>(null);
  const [checking, setChecking] = useState(false);

  const check = async () => {
    setChecking(true);
    try {
      setHealth(await api.health());
      setHealthError(null);
    } catch (e) {
      setHealthError((e as Error).message);
    } finally {
      setChecking(false);
    }
  };
  useEffect(() => {
    check();
  }, []);

  async function clearAllHistory() {
    if (!confirm("Delete ALL conversations? This cannot be undone.")) return;
    try {
      const r = await api.clearHistory();
      toast.success(`Deleted ${r.deleted_conversations} conversation(s)`);
    } catch (e) {
      toast.error((e as Error).message);
    }
  }

  return (
    <div className="mx-auto max-w-3xl px-4 py-8 sm:px-8">
      <PageHeader title="Settings" description="Appearance, chat preferences and backend configuration." />
      <div className="space-y-4">
        <Section title="Appearance" description="Choose a light or dark interface.">
          <div className="inline-flex rounded-lg border border-line bg-surface-2 p-0.5">
            {([["light", Sun, "Light"], ["dark", Moon, "Dark"], ["system", Monitor, "System"]] as const).map(([value, Icon, label]) => (
              <button
                key={value}
                onClick={() => setTheme(value as Theme)}
                className={cn(
                  "flex items-center gap-1.5 rounded-md px-3 py-1.5 text-[13px] font-medium transition-colors",
                  theme === value ? "bg-surface text-ink shadow-card" : "text-muted hover:text-ink",
                )}
              >
                <Icon className="h-3.5 w-3.5" />{label}
              </button>
            ))}
          </div>
        </Section>

        <Section title="Chat" description="Stored in this browser only.">
          <div className="space-y-4">
            <label className="flex items-center justify-between gap-4">
              <span>
                <span className="block text-[13.5px] font-medium text-ink">Stream responses</span>
                <span className="block text-[12.5px] text-muted">Show the answer as it is generated.</span>
              </span>
              <button
                role="switch"
                aria-checked={prefs.stream}
                onClick={() => setPrefs({ stream: !prefs.stream })}
                className={cn("relative h-5 w-9 shrink-0 rounded-full transition-colors", prefs.stream ? "bg-accent" : "bg-line-strong")}
              >
                <span className={cn("absolute top-0.5 h-4 w-4 rounded-full bg-white shadow transition-transform", prefs.stream ? "translate-x-4.5" : "translate-x-0.5")} />
              </button>
            </label>
            <label className="flex items-center justify-between gap-4">
              <span>
                <span className="block text-[13.5px] font-medium text-ink">Passages retrieved per question</span>
                <span className="block text-[12.5px] text-muted">Top-K for semantic search. Default uses the server setting ({health?.config.retrieval_top_k ?? 5}).</span>
              </span>
              <select
                value={prefs.topK ?? ""}
                onChange={(e) => setPrefs({ topK: e.target.value ? Number(e.target.value) : null })}
                className="h-8 rounded-lg border border-line bg-surface px-2 text-[13px] text-ink"
              >
                <option value="">Default</option>
                {[3, 5, 8, 10, 15].map((n) => <option key={n} value={n}>{n}</option>)}
              </select>
            </label>
            <div className="flex items-center justify-between gap-4 border-t border-line pt-4">
              <span>
                <span className="block text-[13.5px] font-medium text-ink">Chat history</span>
                <span className="block text-[12.5px] text-muted">Delete every stored conversation.</span>
              </span>
              <Button size="sm" variant="danger" onClick={clearAllHistory}><Trash2 className="h-3.5 w-3.5" />Clear all</Button>
            </div>
          </div>
        </Section>

        <Section title="Backend" description="Live status of the FastAPI service and its dependencies.">
          <div className="mb-3 flex items-center justify-between gap-3 text-[13px]">
            <code className="truncate rounded bg-surface-2 px-2 py-1 text-muted">{API_URL}</code>
            <Button size="sm" variant="ghost" onClick={check} loading={checking}><RefreshCw className="h-3.5 w-3.5" />Check</Button>
          </div>
          {healthError ? (
            <p className="rounded-lg bg-danger-soft px-3 py-2 text-sm text-danger">{healthError}</p>
          ) : !health ? (
            <Skeleton className="h-40 w-full" />
          ) : (
            <div className="grid gap-4 sm:grid-cols-2">
              <dl className="space-y-1.5 text-[13px]">
                <div className="flex justify-between"><dt className="text-muted">Status</dt><dd className={health.status === "ok" ? "font-medium text-success" : "font-medium text-warning"}>{health.status}</dd></div>
                <div className="flex justify-between"><dt className="text-muted">Version</dt><dd className="text-ink">{health.version}</dd></div>
                {Object.entries(health.checks).map(([k, v]) => (
                  <div key={k} className="flex justify-between">
                    <dt className="text-muted">{({ database: "Database", storage: "Storage", embeddings: "Embeddings", llm: "LLM", tokenizer: "Tokenizer" } as Record<string, string>)[k] ?? k}</dt>
                    <dd className={["ok", "configured", "tiktoken"].includes(v) ? "text-success" : "text-warning"}>{v.replace("_", " ")}</dd>
                  </div>
                ))}
              </dl>
              <dl className="space-y-1.5 text-[13px]">
                {Object.entries(health.config).map(([k, v]) => (
                  <div key={k} className="flex justify-between gap-3">
                    <dt className="text-muted">{CONFIG_LABELS[k] ?? k}</dt>
                    <dd className="truncate text-ink">{String(v)}</dd>
                  </div>
                ))}
              </dl>
            </div>
          )}
        </Section>
      </div>
    </div>
  );
}
