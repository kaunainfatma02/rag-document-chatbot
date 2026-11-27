"use client";

import { useState } from "react";
import { ChevronDown, ExternalLink, FileText } from "lucide-react";
import { cn } from "@/lib/utils";
import type { Source } from "@/types";

export function SourceList({ sources, onOpen }: { sources: Source[]; onOpen: (s: Source) => void }) {
  const [expanded, setExpanded] = useState<number | null>(null);
  if (!sources.length) return null;
  return (
    <div className="mt-3 rounded-xl border border-line bg-surface-2/60 p-2.5">
      <div className="mb-1.5 px-1 text-[11px] font-semibold uppercase tracking-wider text-subtle">Sources</div>
      <ul className="space-y-1">
        {sources.map((s, i) => (
          <li key={`${s.document_id}-${s.page_number}`} className="rounded-lg bg-surface border border-line">
            <div className="flex items-center gap-2 px-2.5 py-1.5">
              <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-md bg-accent-soft text-[10.5px] font-semibold text-accent-text">{i + 1}</span>
              <button
                type="button"
                onClick={() => onOpen(s)}
                className="group flex min-w-0 flex-1 items-center gap-1.5 text-left text-[13px]"
                title="Open PDF at this page"
              >
                <FileText className="h-3.5 w-3.5 shrink-0 text-subtle" />
                <span className="truncate font-medium text-ink group-hover:underline">{s.file_name}</span>
                <span className="shrink-0 text-muted">– Page {s.page_number}</span>
                <ExternalLink className="h-3 w-3 shrink-0 text-subtle opacity-0 transition-opacity group-hover:opacity-100" />
              </button>
              <span className="hidden shrink-0 text-[11px] tabular-nums text-subtle sm:inline" title="Cosine similarity">
                {Math.round(s.similarity * 100)}% match
              </span>
              <button
                type="button"
                onClick={() => setExpanded(expanded === i ? null : i)}
                className="rounded p-0.5 text-subtle hover:text-ink"
                aria-label="Show excerpt"
                aria-expanded={expanded === i}
              >
                <ChevronDown className={cn("h-3.5 w-3.5 transition-transform", expanded === i && "rotate-180")} />
              </button>
            </div>
            {expanded === i && (
              <p className="border-t border-line px-3 py-2 text-[12.5px] leading-relaxed text-muted animate-fade-in">“{s.snippet}”</p>
            )}
          </li>
        ))}
      </ul>
    </div>
  );
}
