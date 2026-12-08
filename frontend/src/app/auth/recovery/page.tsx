"use client";

import React, { useState } from "react";
import Link from "next/link";
import { KeyRound } from "lucide-react";
import { apiFetch } from "@/lib/api";
import { ErrorBanner } from "@/components/StateFeedback";

export default function RecoveryPage() {
  const [email, setEmail] = useState("");
  const [token, setToken] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [requestResult, setRequestResult] = useState<string | null>(null);
  const [confirmResult, setConfirmResult] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);

  const handleRequest = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setRequestResult(null);
    try {
      const res = await apiFetch<{ message: string }>("/auth/recovery/request", {
        method: "POST",
        auth: false,
        body: JSON.stringify({ email: email.trim() }),
      });
      setRequestResult(
        res.message || "If an account exists, recovery instructions were dispatched."
      );
    } catch (err) {
      setError(err);
    }
  };

  const handleConfirm = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setConfirmResult(null);
    try {
      await apiFetch("/auth/recovery/confirm", {
        method: "POST",
        auth: false,
        body: JSON.stringify({ token: token.trim(), new_password: newPassword }),
      });
      setConfirmResult("Password reset complete. You can now sign in with your new password.");
    } catch (err) {
      setError(err);
    }
  };

  return (
    <div className="mx-auto max-w-2xl px-4 py-10">
      <div className="mb-6">
        <h1 className="flex items-center gap-2 text-2xl font-bold text-white">
          <KeyRound className="h-6 w-6 text-[#00d084]" /> Account Recovery
        </h1>
        <p className="mt-1 text-xs text-slate-400">
          Request a recovery token (dispatched to the configured email adapter or local test inbox) and reset your password.
        </p>
      </div>

      {error ? <div className="mb-4"><ErrorBanner error={error} /></div> : null}

      <div className="grid gap-6 md:grid-cols-2">
        <form onSubmit={handleRequest} className="panel space-y-3 p-5">
          <h2 className="text-sm font-semibold text-white">1. Request Recovery</h2>
          <div>
            <label htmlFor="rec-email" className="mb-1 block text-xs text-slate-300">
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
          <button type="submit" className="btn-primary w-full py-2 text-xs">
            Send Recovery Instructions
          </button>
          {requestResult && (
            <p className="rounded border border-[#00d084]/40 bg-[#00d084]/10 p-2 text-xs text-[#00d084]">
              {requestResult}
            </p>
          )}
        </form>

        <form onSubmit={handleConfirm} className="panel space-y-3 p-5">
          <h2 className="text-sm font-semibold text-white">2. Confirm Reset Token</h2>
          <div>
            <label htmlFor="rec-token" className="mb-1 block text-xs text-slate-300">
              Recovery Token
            </label>
            <input
              id="rec-token"
              type="text"
              required
              value={token}
              onChange={(e) => setToken(e.target.value)}
              className="input-dark font-mono"
            />
          </div>
          <div>
            <label htmlFor="rec-pass" className="mb-1 block text-xs text-slate-300">
              New Password
            </label>
            <input
              id="rec-pass"
              type="password"
              required
              minLength={8}
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
              className="input-dark"
            />
          </div>
          <button type="submit" className="btn-amber w-full py-2 text-xs">
            Confirm Password Reset
          </button>
          {confirmResult && (
            <p className="rounded border border-[#00d084]/40 bg-[#00d084]/10 p-2 text-xs text-[#00d084]">
              {confirmResult}{" "}
              <Link href="/auth/login" className="underline">Sign In →</Link>
            </p>
          )}
        </form>
      </div>
    </div>
  );
}
