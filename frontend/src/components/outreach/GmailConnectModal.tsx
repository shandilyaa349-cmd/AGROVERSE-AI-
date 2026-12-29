"use client";

import React, { useCallback, useEffect, useState } from "react";
import { CheckCircle2, ExternalLink, KeyRound, Loader2, Mail, Trash2, X } from "lucide-react";
import { askApi } from "@/lib/ask-api";
import type { GmailConnectionStatus } from "@/lib/ask-types";
import { useDialogFocus } from "@/lib/use-dialog-focus";

export function GmailConnectModal({
  open,
  onClose,
  onStatusChange,
  onNotice,
  onError,
}: {
  open: boolean;
  onClose: () => void;
  onStatusChange?: (status: GmailConnectionStatus) => void;
  onNotice?: (message: string) => void;
  onError?: (err: unknown) => void;
}) {
  const [status, setStatus] = useState<GmailConnectionStatus | null>(null);
  const dialog = useDialogFocus(open, onClose);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);

  const [clientId, setClientId] = useState("");
  const [clientSecret, setClientSecret] = useState("");
  const [refreshToken, setRefreshToken] = useState("");
  const [accessToken, setAccessToken] = useState("");

  const refresh = useCallback(async () => {
    setLoading(true);
    try {
      const next = await askApi.getGmailStatus();
      setStatus(next);
      onStatusChange?.(next);
    } catch (err) {
      onError?.(err);
    } finally {
      setLoading(false);
    }
  }, [onError, onStatusChange]);

  useEffect(() => {
    if (!open) return;
    let active = true;
    askApi
      .getGmailStatus()
      .then((next) => {
        if (!active) return;
        setStatus(next);
        onStatusChange?.(next);
      })
      .catch((err) => {
        if (active) onError?.(err);
      });
    return () => {
      active = false;
    };
  }, [open, onError, onStatusChange]);

  if (!open) return null;

  const handleSaveVault = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    try {
      const updated = await askApi.saveGmailCredentials({
        client_id: clientId.trim() || undefined,
        client_secret: clientSecret.trim() || undefined,
        refresh_token: refreshToken.trim() || undefined,
        access_token: accessToken.trim() || undefined,
      });
      setStatus(updated);
      setClientSecret("");
      setRefreshToken("");
      setAccessToken("");
      onStatusChange?.(updated);
      onNotice?.("Gmail OAuth credentials encrypted and stored in organization Vault.");
    } catch (err) {
      onError?.(err);
    } finally {
      setSaving(false);
    }
  };

  const handleLaunchOAuth = async () => {
    setSaving(true);
    try {
      const { authorize_url } = await askApi.startGmailOAuth({
        client_id: clientId.trim() || undefined,
        client_secret: clientSecret.trim() || undefined,
      });
      window.open(authorize_url, "_blank", "noopener,noreferrer");
      onNotice?.("Google OAuth consent opened. After authorizing, refresh Gmail status here.");
    } catch (err) {
      onError?.(err);
    } finally {
      setSaving(false);
    }
  };

  const handleDisconnect = async () => {
    setSaving(true);
    try {
      const updated = await askApi.disconnectGmail();
      setStatus(updated);
      onStatusChange?.(updated);
      onNotice?.("Disconnected organization Gmail OAuth credentials.");
    } catch (err) {
      onError?.(err);
    } finally {
      setSaving(false);
    }
  };

  return (
    <div ref={dialog} tabIndex={-1}
      role="dialog"
      aria-modal="true"
      aria-label="Connect Gmail OAuth"
      className="fixed inset-0 z-50 flex items-center justify-center overflow-y-auto overscroll-contain bg-black/70 p-4 backdrop-blur-sm"
    >
      <div className="my-auto max-h-[calc(100dvh-2rem)] w-full max-w-lg overflow-y-auto rounded-xl border border-line bg-paper p-5 text-xs text-ink shadow-2xl">
        <div className="flex items-start justify-between gap-3 border-b border-line pb-3">
          <div>
            <h2 className="flex items-center gap-2 text-base font-bold text-ink">
              <Mail className="h-4 w-4 text-brand" />
              Connect Organization Gmail OAuth
            </h2>
            <p className="mt-0.5 text-[11px] text-muted">
              Drafts-only integration (`gmail.compose`). Tokens are encrypted per tenant and scoped to `gmail.googleapis.com`.
            </p>
          </div>
          <button
            type="button"
            aria-label="Close Gmail OAuth wizard"
            onClick={onClose}
            className="min-h-[36px] rounded p-1.5 text-muted hover:bg-elevated hover:text-ink"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="mt-3 rounded-lg border border-line bg-canvas p-3">
          {loading ? (
            <p className="text-muted">Checking Vault Gmail status…</p>
          ) : (
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="space-y-0.5">
                <span className="inline-flex items-center gap-1.5 font-semibold text-ink">
                  <CheckCircle2
                    className={`h-3.5 w-3.5 ${status?.connected ? "text-brand" : "text-warning"}`}
                  />
                  {status?.connected ? "Gmail Drafts Ready" : "Not Connected"}
                </span>
                <p className="text-[11px] text-muted">
                  Mode: <code className="text-muted">{status?.mode || "not_configured"}</code> · Client ID/Secret:{" "}
                  {status?.has_client_credentials ? "saved" : "missing"} · Refresh Token:{" "}
                  {status?.has_refresh_token ? "saved" : "missing"} · Access Token:{" "}
                  {status?.has_access_token ? "active" : "none"}
                </p>
              </div>
              {status && (status.connected || status.has_client_credentials) && (
                <button
                  type="button"
                  disabled={saving}
                  onClick={() => void handleDisconnect()}
                  className="inline-flex min-h-[34px] items-center gap-1 rounded-lg border border-danger-line bg-danger-surface px-2.5 py-1 text-[11px] font-medium text-danger hover:opacity-90 disabled:opacity-50"
                >
                  <Trash2 className="h-3 w-3" /> Disconnect
                </button>
              )}
            </div>
          )}
        </div>

        <form onSubmit={handleSaveVault} className="mt-4 space-y-2.5">
          <p className="flex items-center gap-1 font-semibold text-ink">
            <KeyRound className="h-3.5 w-3.5 text-brand" />
            Guided Vault Credentials &amp; OAuth Flow
          </p>
          <div className="grid gap-2 sm:grid-cols-2">
            <input
              type="text"
              placeholder="Google OAuth Client ID (gmail_client_id)"
              value={clientId}
              onChange={(e) => setClientId(e.target.value)}
              className="modal-input-dark w-full rounded-lg border border-line bg-canvas px-3 py-2 text-xs text-ink placeholder:text-muted focus:border-brand focus:outline-none"
            />
            <input
              type="password"
              placeholder="Google OAuth Client Secret (gmail_client_secret)"
              value={clientSecret}
              onChange={(e) => setClientSecret(e.target.value)}
              className="modal-input-dark w-full rounded-lg border border-line bg-canvas px-3 py-2 text-xs text-ink placeholder:text-muted focus:border-brand focus:outline-none"
            />
          </div>
          <input
            type="password"
            placeholder="Optional Refresh Token (gmail_refresh_token)"
            value={refreshToken}
            onChange={(e) => setRefreshToken(e.target.value)}
            className="modal-input-dark w-full rounded-lg border border-line bg-canvas px-3 py-2 text-xs text-ink placeholder:text-muted focus:border-brand focus:outline-none"
          />
          <input
            type="password"
            placeholder="Optional Access Token (gmail_access_token for localhost testing)"
            value={accessToken}
            onChange={(e) => setAccessToken(e.target.value)}
            className="modal-input-dark w-full rounded-lg border border-line bg-canvas px-3 py-2 text-xs text-ink placeholder:text-muted focus:border-brand focus:outline-none"
          />

          <div className="flex flex-wrap items-center justify-between gap-2 pt-2">
            <button
              type="button"
              disabled={saving}
              onClick={() => void handleLaunchOAuth()}
              className="inline-flex min-h-[38px] items-center gap-1.5 rounded-lg border border-line bg-elevated px-3 py-1.5 text-xs font-medium text-ink hover:bg-leaf disabled:opacity-50"
            >
              <ExternalLink className="h-3.5 w-3.5 text-brand" />
              Authorize via Google OAuth
            </button>
            <div className="flex gap-2">
              <button
                type="button"
                disabled={saving}
                onClick={() => void refresh()}
                className="min-h-[38px] rounded-lg border border-line bg-elevated px-3 py-1.5 text-xs font-medium text-ink hover:bg-leaf disabled:opacity-50"
              >
                Refresh Status
              </button>
              <button
                type="submit"
                aria-busy={saving}
                disabled={saving}
                className="inline-flex min-h-[38px] items-center gap-1.5 rounded-lg bg-action px-3 py-1.5 text-xs font-semibold text-action-ink hover:bg-action-hover disabled:opacity-50"
              >
                {saving ? <><Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" /> Saving…</> : "Save to Vault"}
              </button>
            </div>
          </div>
        </form>
      </div>
    </div>
  );
}
