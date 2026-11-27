"use client";

import { useEffect, useRef, useState } from "react";
import { Check, ChevronDown, Files } from "lucide-react";
import { cn } from "@/lib/utils";
import type { DocumentItem } from "@/types";

export function DocumentFilter({
  documents,
  selected,
  onChange,
}: {
  documents: DocumentItem[];
  selected: string[];
  onChange: (ids: string[]) => void;
}) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const close = (e: MouseEvent) => ref.current && !ref.current.contains(e.target as Node) && setOpen(false);
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, []);

  const indexed = documents.filter((d) => d.status === "indexed");
  const label =
    selected.length === 0
      ? "All documents"
      : selected.length === 1
        ? indexed.find((d) => d.id === selected[0])?.file_name ?? "1 document"
        : `${selected.length} documents`;

  const toggle = (id: string) => onChange(selected.includes(id) ? selected.filter((x) => x !== id) : [...selected, id]);

  return (
    <div className="relative" ref={ref}>
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        className={cn(
          "flex h-8 max-w-[220px] items-center gap-1.5 rounded-lg border px-2.5 text-[13px] transition-colors",
          selected.length ? "border-accent/40 bg-accent-soft text-accent-text" : "border-line bg-surface text-muted hover:text-ink",
        )}
        aria-haspopup="listbox"
        aria-expanded={open}
      >
        <Files className="h-3.5 w-3.5 shrink-0" />
        <span className="truncate">{label}</span>
        <ChevronDown className="h-3.5 w-3.5 shrink-0" />
      </button>
      {open && (
        <div className="absolute right-0 z-20 mt-1.5 w-72 rounded-xl border border-line bg-surface p-1.5 shadow-pop animate-fade-in" role="listbox">
          <button
            onClick={() => onChange([])}
            className="flex w-full items-center justify-between rounded-lg px-2.5 py-2 text-left text-[13px] text-ink hover:bg-surface-2"
          >
            Search all indexed documents
            {selected.length === 0 && <Check className="h-4 w-4 text-accent" />}
          </button>
          <div className="my-1 border-t border-line" />
          {indexed.length === 0 ? (
            <p className="px-2.5 py-2 text-[13px] text-muted">No indexed documents yet.</p>
          ) : (
            <div className="max-h-64 overflow-y-auto scrollbar-thin">
              {indexed.map((d) => (
                <button
                  key={d.id}
                  onClick={() => toggle(d.id)}
                  className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left text-[13px] text-ink hover:bg-surface-2"
                  role="option"
                  aria-selected={selected.includes(d.id)}
                >
                  <span className={cn("flex h-4 w-4 shrink-0 items-center justify-center rounded border", selected.includes(d.id) ? "border-accent bg-accent text-white" : "border-line-strong")}>
                    {selected.includes(d.id) && <Check className="h-3 w-3" />}
                  </span>
                  <span className="truncate">{d.file_name}</span>
                </button>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
