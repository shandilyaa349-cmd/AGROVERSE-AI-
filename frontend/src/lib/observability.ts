/** Optional frontend error reporting hook. Safely no-op when NEXT_PUBLIC_SENTRY_DSN is unset. */

export function reportClientError(error: unknown, context?: Record<string, string>): void {
  const dsn = process.env.NEXT_PUBLIC_SENTRY_DSN?.trim();
  if (!dsn) return;
  try {
    // Minimal non-blocking hook; full SDK can be attached when a Sentry DSN is provisioned.
    const message = error instanceof Error ? error.message : String(error);
    console.error("[observability]", { message, ...context });
  } catch {
    // Never throw from error reporter.
  }
}
