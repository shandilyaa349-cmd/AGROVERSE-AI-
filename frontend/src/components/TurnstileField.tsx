"use client";

import React, { useEffect, useRef, useState } from "react";
import { Shield } from "lucide-react";

const TURNSTILE_SITE_KEY = process.env.NEXT_PUBLIC_TURNSTILE_SITE_KEY?.trim() || "";
const TURNSTILE_SCRIPT_ID = "cloudflare-turnstile-api";

export const TURNSTILE_ENABLED = Boolean(TURNSTILE_SITE_KEY);

type TurnstileWidgetId = string;
type TurnstileRenderOptions = {
  sitekey: string;
  action: string;
  callback: (token: string) => void;
  "expired-callback": () => void;
  "error-callback": () => void;
};

type TurnstileApi = {
  render: (container: HTMLElement, options: TurnstileRenderOptions) => TurnstileWidgetId;
  reset: (widgetId: TurnstileWidgetId) => void;
  remove?: (widgetId: TurnstileWidgetId) => void;
};

declare global {
  interface Window {
    turnstile?: TurnstileApi;
  }
}

let turnstileScriptPromise: Promise<void> | null = null;

function loadTurnstileScript(): Promise<void> {
  if (typeof window === "undefined") return Promise.reject(new Error("Turnstile requires a browser."));
  if (window.turnstile) return Promise.resolve();
  if (turnstileScriptPromise) return turnstileScriptPromise;

  turnstileScriptPromise = new Promise<void>((resolve, reject) => {
    let script = document.getElementById(TURNSTILE_SCRIPT_ID) as HTMLScriptElement | null;
    if (!script) {
      script = document.createElement("script");
      script.id = TURNSTILE_SCRIPT_ID;
      script.src = "https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit";
      script.async = true;
      script.defer = true;
      document.head.appendChild(script);
    }

    const onLoad = () => {
      script?.removeEventListener("load", onLoad);
      script?.removeEventListener("error", onError);
      if (window.turnstile) resolve();
      else {
        turnstileScriptPromise = null;
        reject(new Error("Cloudflare Turnstile did not initialize."));
      }
    };
    const onError = () => {
      script?.removeEventListener("load", onLoad);
      script?.removeEventListener("error", onError);
      turnstileScriptPromise = null;
      reject(new Error("Could not load Cloudflare Turnstile."));
    };

    script.addEventListener("load", onLoad, { once: true });
    script.addEventListener("error", onError, { once: true });
  });

  return turnstileScriptPromise;
}

export function TurnstileField({
  value,
  onChange,
  action,
}: {
  value: string;
  onChange: (token: string) => void;
  action: "signup" | "login" | "rfq";
}) {
  const containerRef = useRef<HTMLDivElement>(null);
  const widgetIdRef = useRef<TurnstileWidgetId | null>(null);
  const issuedTokenRef = useRef(false);
  const [loadError, setLoadError] = useState(false);

  useEffect(() => {
    if (!TURNSTILE_SITE_KEY || !containerRef.current) return;
    let cancelled = false;

    void loadTurnstileScript()
      .then(() => {
        if (cancelled || !containerRef.current || !window.turnstile) return;
        widgetIdRef.current = window.turnstile.render(containerRef.current, {
          sitekey: TURNSTILE_SITE_KEY,
          action,
          callback: (token) => {
            issuedTokenRef.current = true;
            onChange(token);
          },
          "expired-callback": () => {
            issuedTokenRef.current = false;
            onChange("");
          },
          "error-callback": () => {
            issuedTokenRef.current = false;
            onChange("");
            setLoadError(true);
          },
        });
      })
      .catch(() => {
        if (!cancelled) setLoadError(true);
      });

    return () => {
      cancelled = true;
      if (widgetIdRef.current && window.turnstile?.remove) {
        window.turnstile.remove(widgetIdRef.current);
      }
      widgetIdRef.current = null;
      issuedTokenRef.current = false;
    };
  }, [action, onChange]);

  useEffect(() => {
    if (value || !issuedTokenRef.current || !widgetIdRef.current || !window.turnstile) return;
    issuedTokenRef.current = false;
    window.turnstile.reset(widgetIdRef.current);
  }, [value]);

  if (!TURNSTILE_SITE_KEY) {
    return (
      <div className="rounded-lg border border-[#2a3a57] bg-[#0a0f1e]/70 p-3 text-xs">
        <span className="inline-flex items-center gap-1.5 font-medium text-slate-200">
          <Shield className="h-3.5 w-3.5 text-amber-400" aria-hidden="true" />
          Bot protection is not configured for this build.
        </span>
        <p className="mt-1 text-slate-400">
          Local development can continue without a challenge. Production builds require a Turnstile site key.
        </p>
      </div>
    );
  }

  return (
    <div className="rounded-lg border border-[#2a3a57] bg-[#0a0f1e]/70 p-3 text-xs">
      <div className="mb-2 flex items-center gap-1.5 font-medium text-slate-200">
        <Shield className="h-3.5 w-3.5 text-[#00d084]" aria-hidden="true" />
        Bot protection challenge
      </div>
      <div ref={containerRef} aria-label="Cloudflare Turnstile challenge" />
      <p className="mt-2 text-slate-400" aria-live="polite">
        {loadError
          ? "Turnstile could not load. Check your connection and reload the page."
          : value
            ? "Verification complete."
            : "Complete the Cloudflare challenge to continue."}
      </p>
    </div>
  );
}
