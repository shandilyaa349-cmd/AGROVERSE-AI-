"use client";

import React, {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useState,
} from "react";
import {
  apiFetch,
  clearStoredTokens,
  getStoredTokens,
  refreshAccessToken,
  setStoredTokens,
} from "./api";
import { isConfirmedAuthenticationFailure } from "./auth-session";
import type {
  AuthMeResponse,
  AuthSessionResponse,
  MembershipOut,
  OrgOut,
  QuotaOut,
  UserOut,
  UserRole,
} from "./types";

interface AuthContextValue {
  loading: boolean;
  user: UserOut | null;
  org: OrgOut | null;
  membership: MembershipOut | null;
  quota: QuotaOut | null;
  role: UserRole;
  canBuy: boolean;
  canSupply: boolean;
  isAuthenticated: boolean;
  refreshSession: () => Promise<boolean>;
  hydrateMe: () => Promise<void>;
  login: (payload: {
    email: string;
    password: string;
    turnstile_token?: string;
  }) => Promise<AuthSessionResponse>;
  register: (payload: {
    email: string;
    password: string;
    full_name: string;
    org_name: string;
    org_type: "buyer" | "supplier" | "both";
    country_code: string;
    state_region?: string;
    city?: string;
    turnstile_token?: string;
  }) => Promise<AuthSessionResponse>;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [loading, setLoading] = useState(true);
  const [user, setUser] = useState<UserOut | null>(null);
  const [org, setOrg] = useState<OrgOut | null>(null);
  const [membership, setMembership] = useState<MembershipOut | null>(null);
  const [quota, setQuota] = useState<QuotaOut | null>(null);
  const [sessionError, setSessionError] = useState(false);
  const [retryingSession, setRetryingSession] = useState(false);

  const hydrateMe = useCallback(async () => {
    const { accessToken, refreshToken } = getStoredTokens();
    if (!accessToken && !refreshToken) {
      setSessionError(false);
      setUser(null);
      setOrg(null);
      setMembership(null);
      setQuota(null);
      setLoading(false);
      return;
    }

    try {
      const me = await apiFetch<AuthMeResponse>("/auth/me");
      setSessionError(false);
      setUser(me.user);
      setOrg(me.org);
      setMembership(me.membership);
      setQuota(me.quota || null);
    } catch (error) {
      if (isConfirmedAuthenticationFailure(error)) {
        setSessionError(false);
        clearStoredTokens();
        setUser(null);
        setOrg(null);
        setMembership(null);
        setQuota(null);
      } else {
        // A temporary outage or rate limit does not invalidate saved credentials.
        setSessionError(true);
      }
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    Promise.resolve().then(() => {
      if (active) return hydrateMe();
    });
    return () => {
      active = false;
    };
  }, [hydrateMe]);

  useEffect(() => {
    const expired = () => {
      setUser(null); setOrg(null); setMembership(null); setQuota(null);
    };
    window.addEventListener("agroverse-session-expired", expired);
    return () => window.removeEventListener("agroverse-session-expired", expired);
  }, []);

  useEffect(() => {
    const syncSession = (event: StorageEvent) => {
      if (event.key === null || event.key === "agroverse_access_token" || event.key === "agroverse_refresh_token") void hydrateMe();
    };
    const restoreSession = (event: PageTransitionEvent) => { if (event.persisted) void hydrateMe(); };
    window.addEventListener("storage", syncSession);
    window.addEventListener("pageshow", restoreSession);
    return () => { window.removeEventListener("storage", syncSession); window.removeEventListener("pageshow", restoreSession); };
  }, [hydrateMe]);

  const login = useCallback(
    async (payload: {
      email: string;
      password: string;
      turnstile_token?: string;
    }) => {
      const res = await apiFetch<AuthSessionResponse>("/auth/login", {
        method: "POST",
        auth: false,
        body: JSON.stringify(payload),
      });
      setStoredTokens(res.access_token, res.refresh_token);
      setUser(res.user);
      setOrg(res.org);
      setMembership(res.membership);
      void hydrateMe();
      return res;
    },
    [hydrateMe]
  );

  const register = useCallback(
    async (payload: {
      email: string;
      password: string;
      full_name: string;
      org_name: string;
      org_type: "buyer" | "supplier" | "both";
      country_code: string;
      state_region?: string;
      city?: string;
      turnstile_token?: string;
    }) => {
      const res = await apiFetch<AuthSessionResponse>("/auth/register", {
        method: "POST",
        auth: false,
        body: JSON.stringify(payload),
      });
      setStoredTokens(res.access_token, res.refresh_token);
      setUser(res.user);
      setOrg(res.org);
      setMembership(res.membership);
      void hydrateMe();
      return res;
    },
    [hydrateMe]
  );

  const logout = useCallback(async () => {
    const { refreshToken } = getStoredTokens();
    try {
      await apiFetch("/auth/logout", {
        method: "POST",
        body: JSON.stringify({ refresh_token: refreshToken }),
      });
    } catch {
      // Clear local session regardless
    } finally {
      clearStoredTokens();
      setUser(null);
      setOrg(null);
      setMembership(null);
      setQuota(null);
      // Discard the current document and its in-memory private workspace state.
      window.location.replace("/");
    }
  }, []);

  const refreshSession = useCallback(async () => {
    const next = await refreshAccessToken();
    if (!next) {
      const { accessToken, refreshToken } = getStoredTokens();
      if (!accessToken && !refreshToken) {
        setUser(null);
        setOrg(null);
        setMembership(null);
        setQuota(null);
      }
      return false;
    }
    await hydrateMe();
    return true;
  }, [hydrateMe]);

  const role: UserRole = !user
    ? "anonymous"
    : (membership?.role as UserRole) || "buyer";

  const canBuy = Boolean(
    user && (role === "buyer" || role === "admin" || org?.org_type === "both")
  );
  const canSupply = Boolean(
    user && (role === "supplier" || role === "admin" || org?.org_type === "both")
  );

  return (
    <AuthContext.Provider
      value={{
        loading,
        user,
        org,
        membership,
        quota,
        role,
        canBuy,
        canSupply,
        isAuthenticated: Boolean(user),
        refreshSession,
        hydrateMe,
        login,
        register,
        logout,
      }}
    >
      {sessionError && <div role="alert" className="mx-auto my-3 flex max-w-3xl flex-wrap items-center gap-3 rounded-lg border border-line bg-paper p-3 text-sm text-ink">
        <span>Session verification is temporarily unavailable. Your saved session has been kept.</span>
        <button type="button" className="btn-secondary" disabled={retryingSession} onClick={() => {
          setRetryingSession(true);
          void hydrateMe().finally(() => setRetryingSession(false));
        }}>{retryingSession ? "Retrying…" : "Retry session verification"}</button>
      </div>}
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used within AuthProvider");
  }
  return ctx;
}
