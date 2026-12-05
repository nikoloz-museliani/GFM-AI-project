"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { api, getUserId, setUserId } from "@/lib/api";
import type { Bootstrap } from "@/lib/types";

type Toast = { kind: "error" | "success" | "info"; text: string };

type AppContextValue = {
  bootstrap: Bootstrap | null;
  loading: boolean;
  error: string | null;
  userId: string;
  switchUser: (id: string) => void;
  refresh: () => Promise<void>;
  toast: Toast | null;
  notify: (toast: Toast) => void;
  clearToast: () => void;
};

const AppContext = createContext<AppContextValue | null>(null);

export function AppProvider({ children }: { children: React.ReactNode }) {
  const [bootstrap, setBootstrap] = useState<Bootstrap | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [userId, setLocalUserId] = useState("usr_nino");
  const [toast, setToast] = useState<Toast | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const data = await api<Bootstrap>("/bootstrap");
      setBootstrap(data);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "ბექენდთან კავშირი ვერ დამყარდა.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    setLocalUserId(getUserId());
    void load();
    const onChange = () => setLocalUserId(getUserId());
    window.addEventListener("family-ai-user-changed", onChange);
    return () => window.removeEventListener("family-ai-user-changed", onChange);
  }, [load]);

  const switchUser = useCallback(
    (id: string) => {
      setUserId(id);
      setLocalUserId(id);
      void load();
    },
    [load],
  );

  useEffect(() => {
    if (!toast) return;
    const timer = window.setTimeout(() => setToast(null), 5200);
    return () => window.clearTimeout(timer);
  }, [toast]);

  const value = useMemo(
    () => ({
      bootstrap,
      loading,
      error,
      userId,
      switchUser,
      refresh: load,
      toast,
      notify: setToast,
      clearToast: () => setToast(null),
    }),
    [bootstrap, loading, error, userId, switchUser, load, toast],
  );

  return <AppContext.Provider value={value}>{children}</AppContext.Provider>;
}

export function useApp(): AppContextValue {
  const ctx = useContext(AppContext);
  if (!ctx) throw new Error("useApp must be used inside AppProvider");
  return ctx;
}
