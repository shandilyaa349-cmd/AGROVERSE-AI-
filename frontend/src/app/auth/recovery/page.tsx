"use client";

import React, { useState } from "react";
import Link from "next/link";
import { KeyRound } from "lucide-react";
import { apiFetch } from "@/lib/api";
import { TURNSTILE_ENABLED, TurnstileField } from "@/components/TurnstileField";
import { ErrorBanner } from "@/components/StateFeedback";
import { PasswordField } from "@/components/AccountFields";

export default function RecoveryPage() {
  const [email, setEmail] = useState("");
  const [token, setToken] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [challenge, setChallenge] = useState("");
  const [requesting, setRequesting] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [requestResult, setRequestResult] = useState<string | null>(null);
  const [confirmResult, setConfirmResult] = useState<string | null>(null);
  const [requestError, setRequestError] = useState<unknown>(null);
  const [confirmError, setConfirmError] = useState<unknown>(null);

  const handleRequest = async (e: React.FormEvent) => {
    e.preventDefault();
    setRequestError(null);
    if (requesting || confirming || (TURNSTILE_ENABLED && !challenge)) return;
    setRequesting(true);
    setRequestResult(null);
    setConfirmResult(null);
    try {
      const res = await apiFetch<{ message: string }>("/auth/recovery/request", {
        method: "POST",
        auth: false,
        body: JSON.stringify({ email: email.trim(), turnstile_token: challenge || undefined }),
      });
      setRequestResult(
        res.message || "If an account exists, recovery instructions were dispatched."
      );
    } catch (err) {
      setRequestError(err);
    } finally {
      setRequesting(false);
      setChallenge("");
    }
  };

  const handleConfirm = async (e: React.FormEvent) => {
    e.preventDefault();
    if (confirming || requesting || !token.trim()) return;
    setConfirming(true);
    setConfirmError(null);
    setConfirmResult(null);
    try {
      await apiFetch("/auth/recovery/confirm", {
        method: "POST",
        auth: false,
        body: JSON.stringify({ token: token.trim(), new_password: newPassword }),
      });
      setToken("");
      setNewPassword("");
      setRequestResult(null);
      setConfirmResult("Password reset complete. You can now sign in with your new password.");
    } catch (err) {
      setConfirmError(err);
    } finally {
      setConfirming(false);
    }
  };

  return (
    <div className="mx-auto max-w-2xl px-4 py-10">
      <div className="mb-6">
        <h1 className="flex items-center gap-2 text-2xl font-bold text-ink">
          <KeyRound className="h-6 w-6 text-brand" /> Account Recovery
        </h1>
        <p className="mt-1 text-xs text-muted">
          Enter your account email. If you receive a recovery token, use it within 30 minutes to reset your password.
        </p>
        <p className="mt-2 text-sm text-muted">Keep your recovery token private. <Link href="/auth/login" className="text-brand underline">Return to sign in</Link> or <Link href="/help" className="text-brand underline">browse help guides</Link>.</p>
      </div>

      <div className="grid gap-6 md:grid-cols-2">
        <form onSubmit={handleRequest} className="panel space-y-3 p-5">
          <h2 className="text-sm font-semibold text-ink">1. Request Recovery</h2>
          <div>
            <label htmlFor="rec-email" className="mb-1 block text-xs text-muted">
              Account Email
            </label>
            <input
              id="rec-email"
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className="input-dark"
            />
          </div>
          <TurnstileField value={challenge} onChange={setChallenge} action="recovery" />
          {requestError ? <ErrorBanner error={requestError} /> : null}
          <button
            type="submit"
            disabled={requesting || confirming || (TURNSTILE_ENABLED && !challenge)}
            className="btn-primary min-h-[44px] sm:min-h-[38px] w-full py-2 text-xs"
          >
            {requesting ? "Requesting…" : "Send Recovery Instructions"}
          </button>
          {requestResult && (
            <p role="status" className="rounded border border-[#00d084]/40 bg-[#00d084]/12 p-2 text-xs font-medium text-brand">
              {requestResult}
            </p>
          )}
        </form>

        <form onSubmit={handleConfirm} className="panel space-y-3 p-5">
          <h2 className="text-sm font-semibold text-ink">2. Confirm Reset Token</h2>
          <div>
            <label htmlFor="rec-token" className="mb-1 block text-xs text-muted">
              Recovery Token
            </label>
            <input
              id="rec-token"
              type="text"
              autoComplete="one-time-code"
              disabled={confirming}
              required
              value={token}
              onChange={(e) => setToken(e.target.value)}
              className="input-dark font-mono"
            />
          </div>
          <div>
            <label htmlFor="rec-pass" className="mb-1 block text-xs text-muted">
              New Password
            </label>
            <PasswordField id="rec-pass" value={newPassword} onChange={setNewPassword} autoComplete="new-password" minLength={8} />
          </div>
          {confirmError ? <ErrorBanner error={confirmError} /> : null}
          <button
            type="submit"
            disabled={requesting || confirming || !token.trim()}
            className="btn-amber min-h-[44px] sm:min-h-[38px] w-full py-2 text-xs"
          >
            {confirming ? "Resetting…" : "Confirm Password Reset"}
          </button>
          {confirmResult && (
            <p role="status" className="rounded border border-[#00d084]/40 bg-[#00d084]/12 p-2 text-xs font-medium text-brand">
              {confirmResult}{" "}
              <Link href="/auth/login" className="underline">
                Sign In →
              </Link>
            </p>
          )}
        </form>
      </div>
    </div>
  );
}
