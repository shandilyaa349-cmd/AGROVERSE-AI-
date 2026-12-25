/** Resolve the next tab for the WAI-ARIA horizontal tab keyboard pattern. */
export function nextAskTabIndex(key: string, current: number, count: number): number | null {
  if (count < 1 || current < 0 || current >= count) return null;
  if (key === "ArrowRight") return (current + 1) % count;
  if (key === "ArrowLeft") return (current - 1 + count) % count;
  if (key === "Home") return 0;
  if (key === "End") return count - 1;
  return null;
}
