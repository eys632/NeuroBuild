import { useEffect, useState } from 'react';
import { message, request } from './api';

export function usePoll<T>(path: string | null, interval = 3000) {
  const [result, setResult] = useState<{ path: string; data?: T; error?: string }>({ path: '' });
  const [generation, setGeneration] = useState(0);
  useEffect(() => {
    if (!path) return;
    let disposed = false;
    let timer: number;
    const controller = new AbortController();
    async function refresh() {
      try {
        const data = await request<T>(path!, { signal: controller.signal });
        if (!disposed) setResult({ path: path!, data });
      } catch (error) {
        if (!disposed) {
          setResult(previous => ({
            path: path!,
            data: previous.path === path ? previous.data : undefined,
            error: message(error),
          }));
        }
      }
      if (!disposed) timer = window.setTimeout(refresh, interval);
    }
    void refresh();
    return () => {
      disposed = true;
      controller.abort();
      window.clearTimeout(timer);
    };
  }, [path, interval, generation]);
  return {
    data: result.path === path ? result.data : undefined,
    error: result.path === path ? result.error : undefined,
    refresh: () => setGeneration(value => value + 1),
  };
}

export function sessionId() {
  const existing = sessionStorage.getItem('neurobuild-session');
  if (existing) return existing;
  const id = crypto.randomUUID();
  sessionStorage.setItem('neurobuild-session', id);
  return id;
}
