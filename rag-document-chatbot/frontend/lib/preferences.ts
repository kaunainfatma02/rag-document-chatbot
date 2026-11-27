"use client";

import { useEffect, useState } from "react";

export interface Preferences {
  stream: boolean;
  topK: number | null; // null = backend default
}

const KEY = "documind-prefs";
const DEFAULTS: Preferences = { stream: true, topK: null };

export function readPreferences(): Preferences {
  try {
    return { ...DEFAULTS, ...JSON.parse(localStorage.getItem(KEY) || "{}") };
  } catch {
    return DEFAULTS;
  }
}

export function usePreferences() {
  const [prefs, setPrefs] = useState<Preferences>(DEFAULTS);
  useEffect(() => setPrefs(readPreferences()), []);
  const update = (p: Partial<Preferences>) => {
    setPrefs((cur) => {
      const next = { ...cur, ...p };
      try {
        localStorage.setItem(KEY, JSON.stringify(next));
      } catch {
        /* storage unavailable */
      }
      return next;
    });
  };
  return [prefs, update] as const;
}
