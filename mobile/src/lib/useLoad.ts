import { useFocusEffect } from "expo-router";
import { useCallback, useRef, useState } from "react";
import { ApiError } from "../api/client";
import { useSession } from "../auth/session";

/** Loads data when the screen comes into view; refresh() reloads. Signs out on 401. */
export function useLoad<T>(load: () => Promise<T>, pollMs?: number) {
  const { signOut } = useSession();
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const loadRef = useRef(load);
  loadRef.current = load;

  const refresh = useCallback(async () => {
    setLoading(true);
    try {
      setData(await loadRef.current());
      setError(null);
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) return void signOut();
      setError(e instanceof Error ? e.message : "Couldn't load this. Pull down to try again.");
    } finally {
      setLoading(false);
    }
  }, [signOut]);

  useFocusEffect(
    useCallback(() => {
      refresh();
      if (!pollMs) return undefined;
      const t = setInterval(refresh, pollMs);
      return () => clearInterval(t);
    }, [refresh, pollMs]),
  );

  return { data, error, loading, refresh };
}
