"use client";

import React, { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Loader2, LogIn, RefreshCw } from "lucide-react";
import { useAuth } from "@/lib/auth";
import { safeAuthReturn } from "@/lib/auth-return";
import { ErrorBanner } from "@/components/StateFeedback";
import { TURNSTILE_ENABLED, TurnstileField } from "@/components/TurnstileField";
import { PasswordField } from "@/components/AccountFields";

export default function LoginPage() {
  const router = useRouter();
  const { login, isAuthenticated, user, org, refreshSession, logout } = useAuth();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [turnstileToken, setTurnstileToken] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [sessionMsg, setSessionMsg] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (submitting || (TURNSTILE_ENABLED && !turnstileToken)) return;
    setSubmitting(true);
    setError(null);
    try {
      await login({
        email: email.trim(),
        password,
        turnstile_token: turnstileToken.trim() || undefined,
      });
      const next = new URLSearchParams(window.location.search).get("next") ?? "";
      router.replace(safeAuthReturn(next) ?? "/dashboard");
    } catch (err) {
      setError(err);
    } finally {
      setSubmitting(false);
      setTurnstileToken("");
    }
  };

  const handleRenew = async () => {
    const ok = await refreshSession();
    setSessionMsg(
      ok
        ? "Your session has been renewed."
        : "Session renewal failed — please sign in again."
    );
  };

  return (
    <div className="mx-auto max-w-md px-4 py-12">
      <div className="panel p-6 sm:p-8">
        <div className="flex items-center gap-2 text-brand">
          <LogIn className="h-5 w-5" aria-hidden="true" />
          <h1 className="text-xl font-bold text-ink">Sign in</h1>
        </div>
        <p className="mt-1 text-xs text-muted">
          Access your organization, RFQs, and verification vault.
        </p>

        {isAuthenticated && user && (
          <div className="mt-4 rounded-lg border border-leaf-line bg-leaf p-3 text-xs text-ink">
            <p className="font-semibold text-brand">
              Signed in as {user.email} ({org?.name})
            </p>
            {sessionMsg && <p className="mt-1 font-medium text-warning">{sessionMsg}</p>}
            <div className="mt-2.5 flex flex-wrap gap-2">
              <Link href="/dashboard" className="btn-primary min-h-[40px] sm:min-h-[34px] px-3 py-1.5 text-xs">
                Open Dashboard
              </Link>
              <button
                type="button"
                onClick={() => void handleRenew()}
                className="btn-secondary inline-flex min-h-[40px] sm:min-h-[34px] items-center gap-1 px-3 py-1.5 text-xs"
              >
                <RefreshCw className="h-3 w-3" /> Renew Session
              </button>
              <button
                type="button"
                onClick={() => void logout()}
                className="btn-secondary min-h-[40px] sm:min-h-[34px] px-3 py-1.5 text-xs"
              >
                Log Out
              </button>
            </div>
          </div>
        )}

        {error ? (
          <div className="mt-4">
            <ErrorBanner error={error} />
          </div>
        ) : null}

        <form onSubmit={handleSubmit} className="mt-5 space-y-4">
          <div>
            <label htmlFor="login-email" className="mb-1 block text-xs font-medium text-muted">
              Work Email
            </label>
            <input
              id="login-email"
              type="email"
              required
              autoComplete="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="trade@agro-exporter.in"
              className="input-dark"
            />
          </div>

          <div>
            <label htmlFor="login-password" className="mb-1 block text-xs font-medium text-muted">
              Password
            </label>
            <PasswordField id="login-password" value={password} onChange={setPassword} />
          </div>

          <TurnstileField value={turnstileToken} onChange={setTurnstileToken} action="login" />

          <button
            type="submit"
            aria-busy={submitting}
            disabled={submitting || (TURNSTILE_ENABLED && !turnstileToken)}
            className="btn-primary inline-flex min-h-[44px] w-full items-center justify-center gap-2 py-2.5 text-sm"
          >
            {submitting ? <><Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> Signing in...</> : "Sign In"}
          </button>
        </form>

        <div className="mt-5 flex items-center justify-between border-t border-line pt-4 text-xs text-muted">
          <Link href="/auth/recovery" className="hover:text-brand hover:underline">
            Forgot password?
          </Link>
          <Link href="/auth/register" onClick={(event) => {
            const next = safeAuthReturn(new URLSearchParams(window.location.search).get("next"));
            if (next) {
              event.preventDefault(); router.push(`/auth/register?next=${encodeURIComponent(next)}`);
            }
          }} className="font-semibold text-brand hover:underline">
            Join free
          </Link>
        </div>
      </div>
    </div>
  );
}
