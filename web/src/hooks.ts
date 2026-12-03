import { useCallback, useEffect, useState } from "react";
import { api } from "./api";

export function useApi<T>(path: string | null, pollMs = 0) {
  const [state, setState] = useState<{ path: string | null; data: T | null; error: string | null }>(
    { path: null, data: null, error: null });
  const [tick, setTick] = useState(0);
  useEffect(() => {
    if (!path) return;
    let live = true;
    const load = () => api<T>(path)
      .then((data) => live && setState({ path, data, error: null }))
      .catch((e: Error) => live && setState({ path, data: null, error: e.message }));
    load();
    const timer = pollMs ? setInterval(load, pollMs) : undefined;
    return () => { live = false; clearInterval(timer); };
  }, [path, pollMs, tick]);
  const reload = useCallback(() => setTick((t) => t + 1), []);
  const fresh = state.path === path;
  return { data: fresh ? state.data : null, error: fresh ? state.error : null,
    loading: path !== null && !fresh, reload };
}

/** Hash routing: #/page?key=value */
export function useRoute() {
  const [hash, setHash] = useState(location.hash);
  useEffect(() => {
    const update = () => setHash(location.hash);
    addEventListener("hashchange", update);
    return () => removeEventListener("hashchange", update);
  }, []);
  const [path, query = ""] = hash.replace(/^#\/?/, "").split("?");
  return { page: path || "evaluations", params: new URLSearchParams(query) };
}

export function go(page: string, params: Record<string, string> = {}) {
  const query = new URLSearchParams(params).toString();
  location.hash = `/${page}${query ? `?${query}` : ""}`;
}
