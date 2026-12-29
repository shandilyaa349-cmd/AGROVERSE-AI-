"use client";

import React, { createContext, useContext, useEffect, useState, useSyncExternalStore } from "react";
import { Download, RefreshCw, WifiOff, X } from "lucide-react";

interface BeforeInstallPromptEvent extends Event {
  prompt: () => Promise<void>;
  userChoice: Promise<{ outcome: "accepted" | "dismissed" }>;
}

function subscribeOnline(cb: () => void) {
  window.addEventListener("online", cb);
  window.addEventListener("offline", cb);
  return () => {
    window.removeEventListener("online", cb);
    window.removeEventListener("offline", cb);
  };
}

const InstallContext = createContext<{ available: boolean; install: () => Promise<boolean> }>({
  available: false,
  install: async () => false,
});

export function InstallAppButton() {
  const { available, install } = useContext(InstallContext);
  const [instructions, setInstructions] = useState(false);
  const [platform, setPlatform] = useState<"ios" | "other" | null>(null);
  useEffect(() => {
    const ios = /iPad|iPhone|iPod/.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
    const standalone = matchMedia("(display-mode: standalone)").matches || Boolean((navigator as Navigator & { standalone?: boolean }).standalone);
    if (!standalone) queueMicrotask(() => setPlatform(ios ? "ios" : "other"));
  }, []);
  if (!available && !platform) return null;
  return (
    <div><button type="button" onClick={() => { if (available) void install(); else setInstructions(v => !v); }}
      aria-expanded={!available ? instructions : undefined} className="mt-3 inline-flex min-h-[44px] items-center gap-2 text-sm font-semibold text-brand hover:underline">
      <Download className="h-4 w-4" aria-hidden="true" /> Install app
    </button>{instructions && <p className="max-w-sm text-sm text-muted" role="status">{platform === "ios"
      ? "In Safari, tap Share, then Add to Home Screen."
      : "Open your browser menu and choose Install app or Add to Home screen if available. Installation requires a supported browser and a secure connection."}</p>}</div>
  );
}

export function PwaProvider({ children }: { children: React.ReactNode }) {
  const [installEvent, setInstallEvent] =
    useState<BeforeInstallPromptEvent | null>(null);
  const [waiting, setWaiting] = useState<ServiceWorker | null>(null);
  const [reconnected, setReconnected] = useState(false);

  const isOffline = useSyncExternalStore(
    subscribeOnline,
    () => !navigator.onLine,
    () => false
  );

  useEffect(() => {
    let mounted = true;
    let registration: ServiceWorkerRegistration | undefined;
    let reloadRequested = false;
    let timer: number | undefined;
    const controllerChange = () => { if (reloadRequested) window.location.reload(); };
    const requestUpdate = () => { if (registration?.waiting) { reloadRequested = true; registration.waiting.postMessage({ type: "SKIP_WAITING" }); } };
    const online = () => { setReconnected(true); window.clearTimeout(timer); timer = window.setTimeout(() => setReconnected(false), 4000); };
    const offline = () => setReconnected(false);
    const installed = () => setInstallEvent(null);
    const viewport = window.visualViewport;
    const resizeViewport = () => {
      const active = document.activeElement;
      const editing = active instanceof HTMLElement && (
        active.matches("textarea, select, [contenteditable='true']") ||
        (active instanceof HTMLInputElement && !["checkbox", "radio", "button", "submit", "reset", "file", "range", "color"].includes(active.type))
      );
      const inset = editing && viewport ? Math.max(0, window.innerHeight - viewport.height - viewport.offsetTop) : 0;
      const keyboardOpen = inset > 120;
      document.documentElement.style.setProperty("--keyboard-inset", `${keyboardOpen ? Math.round(inset) : 0}px`);
      document.documentElement.toggleAttribute("data-keyboard-open", keyboardOpen);
      if (keyboardOpen && active instanceof HTMLElement) {
        active.scrollIntoView({ block: "nearest", behavior: "auto" });
      }
    };
    const focusViewport = () => window.requestAnimationFrame(resizeViewport);
    viewport?.addEventListener("resize", resizeViewport);
    viewport?.addEventListener("scroll", resizeViewport);
    document.addEventListener("focusin", focusViewport);
    document.addEventListener("focusout", focusViewport);
    const update = () => { if (mounted && registration?.waiting && navigator.serviceWorker.controller) setWaiting(registration.waiting); };
    if ("serviceWorker" in navigator && process.env.NODE_ENV === "production") {
      navigator.serviceWorker.register("/sw.js").then(reg => {
        if (!mounted) return;
        registration = reg; update();
        reg.addEventListener("updatefound", () => reg.installing?.addEventListener("statechange", update));
      }).catch(() => undefined);
      navigator.serviceWorker.addEventListener("controllerchange", controllerChange);
    }
    const applyUpdate = () => requestUpdate();
    window.addEventListener("agroverse-apply-pwa-update", applyUpdate);
    window.addEventListener("online", online);
    window.addEventListener("offline", offline);
    window.addEventListener("appinstalled", installed);

    const handleBeforeInstall = (e: Event) => {
      e.preventDefault();
      setInstallEvent(e as BeforeInstallPromptEvent);
    };

    window.addEventListener("beforeinstallprompt", handleBeforeInstall);
    return () => {
      mounted = false;
      viewport?.removeEventListener("resize", resizeViewport);
      viewport?.removeEventListener("scroll", resizeViewport);
      document.removeEventListener("focusin", focusViewport);
      document.removeEventListener("focusout", focusViewport);
      document.documentElement.style.removeProperty("--keyboard-inset");
      document.documentElement.removeAttribute("data-keyboard-open");
      window.clearTimeout(timer);
      window.removeEventListener("agroverse-apply-pwa-update", applyUpdate);
      window.removeEventListener("online", online);
      window.removeEventListener("offline", offline);
      window.removeEventListener("appinstalled", installed);
      if ("serviceWorker" in navigator) navigator.serviceWorker.removeEventListener("controllerchange", controllerChange);
      window.removeEventListener("beforeinstallprompt", handleBeforeInstall);
    };
  }, []);

  const triggerInstall = async () => {
    if (!installEvent) return false;
    try { await installEvent.prompt(); return (await installEvent.userChoice).outcome === "accepted"; }
    catch { return false; }
    finally { setInstallEvent(null); }
  };

  return (
    <InstallContext.Provider value={{ available: Boolean(installEvent), install: triggerInstall }}>
      {isOffline && (
        <div
          role="status"
          className="border-b border-warning-line bg-warning-surface px-4 py-2 text-center text-xs font-medium text-warning"
        >
          <span className="inline-flex items-center gap-1.5">
            <WifiOff className="h-3.5 w-3.5" aria-hidden="true" />
            Offline. Live listings, research and account actions require a connection.
          </span>
        </div>
      )}
      {!isOffline && reconnected && <div role="status" className="pwa-notice">Connection restored. You can retry your action.</div>}
      {waiting && <div role="status" className="pwa-notice">An app update is ready. Save your work before updating.
        <button type="button" onClick={() => window.dispatchEvent(new Event("agroverse-apply-pwa-update"))}><RefreshCw size={16} /> Update</button>
        <button type="button" aria-label="Dismiss update notice" onClick={() => setWaiting(null)}><X size={16} /></button></div>}
      {children}
    </InstallContext.Provider>
  );
}
