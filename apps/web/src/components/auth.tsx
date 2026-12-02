"use client";

import { usePathname, useRouter } from "next/navigation";
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";

import { api, ApiError, setCsrfToken } from "@/lib/api";
import type { Me } from "@/lib/types";

interface AuthState {
  user: Me | null;
  loading: boolean;
  login(email: string, password: string): Promise<void>;
  register(email: string, password: string, displayName: string): Promise<void>;
  logout(): Promise<void>;
  refresh(): Promise<void>;
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<Me | null>(null);
  const [loading, setLoading] = useState(true);

  const accept = useCallback((me: Me | null) => {
    setCsrfToken(me?.csrf_token ?? "");
    setUser(me);
  }, []);

  const refresh = useCallback(async () => {
    try {
      accept(await api<Me>("/auth/me"));
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) accept(null);
      else throw err;
    } finally {
      setLoading(false);
    }
  }, [accept]);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- async session load; state is set after the request resolves
    refresh().catch(() => setLoading(false));
  }, [refresh]);

  const value = useMemo<AuthState>(
    () => ({
      user,
      loading,
      refresh,
      async login(email, password) {
        accept(await api<Me>("/auth/login", { method: "POST", body: { email, password } }));
      },
      async register(email, password, displayName) {
        accept(await api<Me>("/auth/register", { method: "POST", body: { email, password, display_name: displayName } }));
      },
      async logout() {
        try {
          await api<void>("/auth/logout", { method: "POST" });
        } finally {
          accept(null);
        }
      },
    }),
    [user, loading, refresh, accept],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside <AuthProvider>");
  return ctx;
}

/** Client-side guard for authenticated pages; the API enforces authorization independently. */
export function RequireAuth({ children }: { children: ReactNode }) {
  const { user, loading } = useAuth();
  const router = useRouter();
  const pathname = usePathname();

  useEffect(() => {
    if (!loading && !user) router.replace(`/login?next=${encodeURIComponent(pathname)}`);
  }, [loading, user, router, pathname]);

  if (loading || !user) {
    return (
      <div className="flex min-h-screen items-center justify-center text-sm text-slate-500" role="status">
        Loading…
      </div>
    );
  }
  return <>{children}</>;
}
