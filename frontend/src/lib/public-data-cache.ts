// Browser-memory cache for explicitly anonymous marketplace reads only.
const TTL_MS = 15_000;
const MAX_ENTRIES = 48;
const entries = new Map<string, { value: unknown; expires: number }>();
let generation = 0;

export function isCacheablePublicPath(path: string): boolean {
  const pathname = path.split("?")[0];
  return pathname === "/products" || pathname === "/companies" || pathname === "/rfqs/public" ||
    /^\/companies\/[0-9a-f-]{36}\/public-rfqs$/i.test(pathname);
}

export function readPublicData(path: string, locale = "", now = Date.now()): unknown {
  if (!isCacheablePublicPath(path)) return undefined;
  const key = locale + "\0" + path;
  const entry = entries.get(key);
  if (!entry || entry.expires <= now) {
    entries.delete(key);
    return undefined;
  }
  return entry.value;
}

export function publicCacheGeneration() { return generation; }

export function storePublicData(path: string, value: unknown, requestGeneration: number, locale = "", now = Date.now()) {
  if (!isCacheablePublicPath(path) || requestGeneration !== generation) return;
  const key = locale + "\0" + path;
  entries.delete(key);
  if (entries.size >= MAX_ENTRIES) entries.delete(entries.keys().next().value!);
  entries.set(key, { value, expires: now + TTL_MS });
}

export function invalidatePublicData() {
  generation++;
  entries.clear();
}
