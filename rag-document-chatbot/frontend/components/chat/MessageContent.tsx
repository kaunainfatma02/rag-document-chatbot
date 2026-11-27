"use client";

import { Fragment, type ReactNode } from "react";
import type { Source } from "@/types";

/**
 * Minimal, safe renderer for assistant answers: paragraphs, bullet / numbered lists,
 * **bold**, and [S1] citation markers rendered as clickable chips. No HTML injection.
 */
export function MessageContent({
  text,
  sources,
  onCite,
}: {
  text: string;
  sources: Source[];
  onCite?: (s: Source) => void;
}) {
  const byRef = new Map(sources.map((s) => [s.ref, s]));
  const order = new Map(sources.map((s, i) => [s.ref, i + 1]));

  const inline = (line: string, keyBase: string): ReactNode[] => {
    const parts = line.split(/(\*\*[^*]+\*\*|\[S\d+\])/g).filter(Boolean);
    return parts.map((part, i) => {
      const key = `${keyBase}-${i}`;
      const cite = part.match(/^\[S(\d+)\]$/);
      if (cite) {
        const ref = Number(cite[1]);
        const src = byRef.get(ref);
        if (!src) return null; // marker not (yet) validated - hide while streaming
        return (
          <button
            key={key}
            type="button"
            onClick={() => onCite?.(src)}
            title={`${src.file_name} – Page ${src.page_number}`}
            className="mx-0.5 inline-flex h-[18px] min-w-[18px] -translate-y-px items-center justify-center rounded-md bg-accent-soft px-1 align-middle text-[10.5px] font-semibold text-accent-text transition-colors hover:bg-accent hover:text-white"
          >
            {order.get(ref)}
          </button>
        );
      }
      if (part.startsWith("**") && part.endsWith("**")) return <strong key={key} className="font-semibold text-ink">{part.slice(2, -2)}</strong>;
      return <Fragment key={key}>{part}</Fragment>;
    });
  };

  const blocks: ReactNode[] = [];
  const lines = text.split("\n");
  let list: { ordered: boolean; items: string[] } | null = null;
  const flush = () => {
    if (!list) return;
    const Tag = list.ordered ? "ol" : "ul";
    blocks.push(
      <Tag key={`l${blocks.length}`} className={list.ordered ? "my-2 list-decimal space-y-1 pl-5" : "my-2 list-disc space-y-1 pl-5"}>
        {list.items.map((it, i) => <li key={i}>{inline(it, `li${blocks.length}-${i}`)}</li>)}
      </Tag>,
    );
    list = null;
  };

  lines.forEach((raw, idx) => {
    const line = raw.trimEnd();
    const bullet = line.match(/^\s*[-*•]\s+(.*)$/);
    const numbered = line.match(/^\s*\d+[.)]\s+(.*)$/);
    if (bullet || numbered) {
      const ordered = !!numbered;
      if (!list || list.ordered !== ordered) {
        flush();
        list = { ordered, items: [] };
      }
      list.items.push((bullet || numbered)![1]);
      return;
    }
    flush();
    if (!line.trim()) return;
    const heading = line.match(/^#{1,4}\s+(.*)$/);
    if (heading) {
      blocks.push(<p key={`h${idx}`} className="mt-3 font-semibold text-ink">{inline(heading[1], `h${idx}`)}</p>);
      return;
    }
    blocks.push(<p key={`p${idx}`} className="my-1.5 first:mt-0 last:mb-0">{inline(line, `p${idx}`)}</p>);
  });
  flush();

  return <div className="text-[14.5px] leading-relaxed text-ink/90">{blocks}</div>;
}
