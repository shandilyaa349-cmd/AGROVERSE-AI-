"use client";

import React, { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { LogIn, RefreshCw } from "lucide-react";
import { useAuth } from "@/lib/auth";
import { ErrorBanner } from "@/components/StateFeedback";
import { TURNSTILE_ENABLED, TurnstileField } from "@/components/TurnstileField";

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
    setSubmitting(true);
    setError(null);
    try {
      await login({
        email: email.trim(),
        password,
        turnstile_token: turnstileToken.trim() || undefined,
      });
      router.push("/dashboard");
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
        <div className="flex items-center gap-2 text-[#00d084]">
          <LogIn className="h-5 w-5" aria-hidden="true" />
          <h1 className="text-xl font-bold text-white">Sign In to AGROVERSE AI</h1>
        </div>
        <p className="mt-1 text-xs text-slate-400">
          Access your buyer or supplier organization, RFQs, quotes, and verification vault.
        </p>

        {isAuthenticated && user && (
          <div className="mt-4 rounded-lg border border-[#00d084]/40 bg-[#00d084]/10 p-3 text-xs text-slate-200">
            <p className="font-semibold text-[#00d084]">
              Signed in as {user.email} ({org?.name})
            </p>
            {sessionMsg && <p className="mt-1 text-amber-300">{sessionMsg}</p>}
            <div className="mt-2.5 flex flex-wrap gap-2">
              <Link href="/dashboard" className="btn-primary px-3 py-1.5 text-xs">
                Open Dashboard
              </Link>
              <button
                type="button"
                onClick={() => void handleRenew()}
                className="btn-secondary inline-flex items-center gap-1 px-3 py-1.5 text-xs"
              >
                <RefreshCw className="h-3 w-3" /> Renew Session
              </button>
              <button
                type="button"
                onClick={() => void logout()}
                className="btn-secondary px-3 py-1.5 text-xs"
              >
                Log Out
              </button>
            </div>
          </div>
        )}

        {error ? <div className="mt-4"><ErrorBanner error={error} /></div> : null}

        <form onSubmit={handleSubmit} className="mt-5 space-y-4">
          <div>
            <label htmlFor="login-email" className="mb-1 block text-xs font-medium text-slate-300">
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
            <label htmlFor="login-password" className="mb-1 block text-xs font-medium text-slate-300">
              Password
            </label>
            <input
              id="login-password"
              type="password"
              required
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="input-dark"
            />
          </div>

          <TurnstileField value={turnstileToken} onChange={setTurnstileToken} action="login" />

          <button
            type="submit"
            disabled={submitting || (TURNSTILE_ENABLED && !turnstileToken)}
            className="btn-primary w-full py-2.5 text-sm"
          >
            {submitting ? "Signing in..." : "Sign In"}
          </button>
        </form>

        <div className="mt-5 flex items-center justify-between border-t border-[#25334d] pt-4 text-xs text-slate-400">
          <Link href="/auth/recovery" className="hover:text-[#00d084]">
            Forgot password?
          </Link>
          <Link href="/auth/register" className="font-semibold text-[#00d084] hover:underline">
            Join free →
          </Link>
        </div>
      </div>
    </div>
  );
}
