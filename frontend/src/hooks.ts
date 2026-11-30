import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";

import { get, type Params } from "./api";

interface State<T> { data: T | null; error: string | null; loading: boolean }

const cache = new Map<string, unknown>();

/** Fetch an API path; re-fetches when the params change. Results are cached for the session. */
export function useApi<T>(path: string | null, params?: Params): State<T> {
  const key = path ? `${path}?${JSON.stringify(params ?? {})}` : "";
  const [state, setState] = useState<State<T>>(() => ({
    data: (cache.get(key) as T) ?? null, error: null, loading: !!path && !cache.has(key),
  }));

  useEffect(() => {
    if (!path) return;
    if (cache.has(key)) {
      setState({ data: cache.get(key) as T, error: null, loading: false });
      return;
    }
    let alive = true;
    setState((s) => ({ ...s, loading: true, error: null }));
    get<T>(path, params)
      .then((data) => {
        cache.set(key, data);
        if (alive) setState({ data, error: null, loading: false });
      })
      .catch((err: Error) => alive && setState({ data: null, error: err.message, loading: false }));
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);
  return state;
}

/** The global filters live in the URL so every view can be bookmarked and shared. */
export const FILTER_KEYS = ["year", "month", "kind", "org", "channel", "section", "target_unit", "product_group",
  "level0", "level1", "level2", "level3", "level4", "agent", "customer", "city", "product"] as const;

export function useFilters() {
  const [search, setSearch] = useSearchParams();
  const filters = useMemo(() => {
    const out: Record<string, string> = {};
    for (const key of FILTER_KEYS) {
      const value = search.get(key);
      if (value) out[key] = value;
    }
    return out;
  }, [search]);

  function update(changes: Record<string, string | number | null | undefined>) {
    const next = new URLSearchParams(search);
    for (const [key, value] of Object.entries(changes)) {
      if (value === null || value === undefined || value === "") next.delete(key);
      else next.set(key, String(value));
    }
    setSearch(next, { replace: false });
  }

  function clear() {
    const next = new URLSearchParams();
    for (const [key, value] of search.entries()) {
      if (!(FILTER_KEYS as readonly string[]).includes(key)) next.set(key, value);
    }
    setSearch(next);
  }

  return { filters, update, clear, search };
}

/** A view-local option kept in the URL (tab, measure, …). */
export function useUrlOption(name: string, fallback: string): [string, (value: string) => void] {
  const [search, setSearch] = useSearchParams();
  const value = search.get(name) ?? fallback;
  return [value, (next: string) => {
    const params = new URLSearchParams(search);
    if (next === fallback) params.delete(name);
    else params.set(name, next);
    setSearch(params, { replace: true });
  }];
}
