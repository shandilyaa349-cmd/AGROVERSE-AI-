"use client";

import { useCallback, useState } from "react";
import { createTradeSubmissionLock } from "../../lib/trade-submission";

// The lock closes the gap before React renders the disabled controls.
export function useTradeSubmission() {
  const [lock] = useState(() => createTradeSubmissionLock());
  const [busy, setBusy] = useState(false);
  const run = useCallback(async (action: () => Promise<void>) => {
    await lock(async () => {
      setBusy(true);
      try { await action(); } finally { setBusy(false); }
    });
  }, [lock]);
  return { busy, run };
}
