/**
 * Only an explicit authorization response proves that the stored credentials
 * are no longer usable. Network failures, timeouts, and server errors must not
 * sign a user out.
 */
export function isConfirmedAuthenticationFailure(error: unknown): boolean {
  if (!error || typeof error !== "object" || !("status" in error)) {
    return false;
  }

  const status = (error as { status?: unknown }).status;
  return status === 401 || status === 403;
}
