/** Return a navigable public source URL, or null for unsafe/ambiguous input. */
export function publicSourceUrl(value?: string | null): string | null {
  if (!value || /[\s\\\u0000-\u001f\u007f]/.test(value) || !/^https?:\/\//i.test(value)) return null;
  try {
    const url = new URL(value);
    return ["http:", "https:"].includes(url.protocol) && !url.username && !url.password ? url.href : null;
  } catch {
    return null;
  }
}

/** Only authenticated API file downloads may receive the browser's bearer token. */
export function privateScreenshotUrl(value: string, apiOrigin: string): string | null {
  if (!/^\/api\/v1\/files\/download\/[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+$/.test(value)) return null;
  try {
    const origin = new URL(apiOrigin);
    if (!["http:", "https:"].includes(origin.protocol) || origin.username || origin.password || origin.search || origin.hash) return null;
    return origin.href.replace(/\/$/, "") + value;
  } catch {
    return null;
  }
}
