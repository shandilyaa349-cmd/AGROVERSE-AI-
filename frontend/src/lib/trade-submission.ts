export function createTradeSubmissionLock() {
  let locked = false;
  return async (action: () => Promise<void>) => {
    if (locked) return;
    locked = true;
    try { await action(); } finally { locked = false; }
  };
}
