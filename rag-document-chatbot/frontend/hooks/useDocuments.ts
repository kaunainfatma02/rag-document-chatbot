"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "@/services/api";
import type { DocumentItem } from "@/types";

const ACTIVE = new Set(["uploaded", "processing"]);

/** Loads documents and keeps polling while any are still being processed. */
export function useDocuments(search = "") {
  const [documents, setDocuments] = useState<DocumentItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  const load = useCallback(async () => {
    try {
      const res = await api.listDocuments({ search: search || undefined });
      setDocuments(res.items);
      setError(null);
      return res.items;
    } catch (e) {
      setError((e as Error).message);
      return null;
    } finally {
      setLoading(false);
    }
  }, [search]);

  useEffect(() => {
    let cancelled = false;
    const tick = async () => {
      const items = await load();
      if (cancelled) return;
      const busy = items?.some((d) => ACTIVE.has(d.status));
      timer.current = setTimeout(tick, busy ? 2000 : 15000);
    };
    tick();
    return () => {
      cancelled = true;
      if (timer.current) clearTimeout(timer.current);
    };
  }, [load]);

  return { documents, loading, error, refresh: load, setDocuments };
}
