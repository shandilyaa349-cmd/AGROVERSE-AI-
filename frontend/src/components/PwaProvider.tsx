"use client";

import React, { useEffect, useState, useSyncExternalStore } from "react";
import { Download, WifiOff } from "lucide-react";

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

export function PwaProvider() {
  const [installEvent, setInstallEvent] =
    useState<BeforeInstallPromptEvent | null>(null);
  const [dismissed, setDismissed] = useState(false);

  const isOffline = useSyncExternalStore(
    subscribeOnline,
    () => !navigator.onLine,
    () => false
  );

  useEffect(() => {
    if ("serviceWorker" in navigator) {
      navigator.serviceWorker.register("/sw.js").catch(() => undefined);
    }

    const handleBeforeInstall = (e: Event) => {
      e.preventDefault();
      setInstallEvent(e as BeforeInstallPromptEvent);
    };

    window.addEventListener("beforeinstallprompt", handleBeforeInstall);
    return () => {
      window.removeEventListener("beforeinstallprompt", handleBeforeInstall);
    };
  }, []);

  const triggerInstall = async () => {
    if (!installEvent) return;
    await installEvent.prompt();
    await installEvent.userChoice;
    setInstallEvent(null);
  };

  return (
    <>
      {isOffline && (
        <div
          role="status"
          className="border-b border-amber-500/40 bg-amber-950/70 px-4 py-2 text-center text-xs font-medium text-amber-200"
        >
          <span className="inline-flex items-center gap-1.5">
            <WifiOff className="h-3.5 w-3.5" aria-hidden="true" />
            Offline mode active — cached marketplace shell is shown; live API writes require connectivity.
          </span>
        </div>
      )}
      {installEvent && !dismissed && (
        <div role="status" className="flex flex-col gap-3 border-b border-[#dedfd4] bg-[#f1f0e8] px-4 py-3 sm:flex-row sm:items-center sm:justify-between sm:px-8">
          <div>
          <p className="text-xs font-semibold text-white">
            Install AGROVERSE AI App
          </p>
          <p className="mt-1 text-xs text-slate-300">
            Add this PWA to your home screen or desktop for faster RFQ & catalog access.
          </p>
          </div>
          <div className="mt-3 flex items-center gap-2 sm:mt-0">
            <button
              type="button"
              onClick={triggerInstall}
              className="btn-primary inline-flex items-center gap-1.5 px-3 py-1.5 text-xs"
            >
              <Download className="h-3.5 w-3.5" aria-hidden="true" />
              Install PWA
            </button>
            <button
              type="button"
              onClick={() => setDismissed(true)}
              className="btn-secondary px-2.5 py-1.5 text-xs"
            >
              Dismiss
            </button>
          </div>
        </div>
      )}
    </>
  );
}
