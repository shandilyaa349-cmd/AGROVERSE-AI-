import { ApiClientError } from "./api";

/** Only temporary transport failures are safe to retry automatically for reads. */
export function isTemporaryConnectionError(error: unknown): boolean {
  return error instanceof ApiClientError && (
    ["NETWORK_UNREACHABLE", "REQUEST_TIMEOUT", "AUTH_REFRESH_UNAVAILABLE"].includes(error.code) ||
    [500, 502, 503, 504].includes(error.status)
  );
}
