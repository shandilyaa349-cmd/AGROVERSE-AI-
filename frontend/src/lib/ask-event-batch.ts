import type { AskAgentEvent } from "./ask-types";

/** Merge a burst of events with one pass over the existing sequence numbers. */
export function mergeAskEvents(previous: AskAgentEvent[], incoming: AskAgentEvent[]): AskAgentEvent[] {
  if (!incoming.length) return previous;
  const seen = new Set(previous.map(event => event.seq));
  const added: AskAgentEvent[] = [];
  for (const event of incoming) {
    if (seen.has(event.seq)) continue;
    seen.add(event.seq);
    added.push(event);
  }
  return added.length ? [...previous, ...added] : previous;
}

/** Coalesce frames decoded in the same stream read without delaying live updates. */
export function createAskEventBatcher(deliver: (events: AskAgentEvent[]) => void) {
  let pending: AskAgentEvent[] = [];
  let scheduled = false;
  let disposed = false;
  return {
    push(event: AskAgentEvent) {
      if (disposed) return;
      pending.push(event);
      if (scheduled) return;
      scheduled = true;
      queueMicrotask(() => {
        scheduled = false;
        if (disposed || !pending.length) return;
        const batch = pending;
        pending = [];
        deliver(batch);
      });
    },
    dispose() {
      disposed = true;
      pending = [];
    },
  };
}
