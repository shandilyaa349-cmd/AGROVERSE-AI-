/** Server-side client. Never put partner keys in browser bundles. */
export type PartnerPath = "/products" | "/suppliers" | "/buyers" | "/rfqs" | "/shipments" | "/research";
export type Page<T> = { items: T[]; total: number; limit: number; offset: number; synthetic: boolean };
export type Product = { id: string; title: string; hs_code: string; origin_country: string; moq: string | number; unit: string; supplier_id: string };

export class PartnerClient {
  private base: string;
  constructor(baseUrl: string, private key: string) {
    const url = new URL(baseUrl);
    if (url.username || url.password || url.search || url.hash ||
      (url.protocol !== "https:" && !(url.protocol === "http:" && ["localhost", "127.0.0.1", "[::1]"].includes(url.hostname)))) {
      throw new Error("Use HTTPS or a loopback development URL.");
    }
    this.base = baseUrl.replace(/\/$/, "") + "/api/partner/v1";
  }
  async request<T>(method: "GET" | "POST", path: PartnerPath,
    options: { params?: Record<string, string>; body?: unknown; idempotencyKey?: string } = {}): Promise<T> {
    if (!["/products", "/suppliers", "/buyers", "/rfqs", "/shipments", "/research"].includes(path)) throw new Error("Unsupported endpoint");
    if (method === "POST" && !options.idempotencyKey) throw new Error("Writes require a stable idempotency key");
    const url = this.base + path + (options.params ? "?" + new URLSearchParams(options.params) : "");
    const headers: Record<string, string> = { "X-API-Key": this.key, Accept: "application/json" };
    if (options.body !== undefined) headers["Content-Type"] = "application/json";
    if (options.idempotencyKey) headers["Idempotency-Key"] = options.idempotencyKey;
    for (let attempt = 0; attempt < 3; attempt++) {
      const res = await fetch(url, { method, headers, body: options.body === undefined ? undefined : JSON.stringify(options.body),
        redirect: "error", signal: AbortSignal.timeout(15000) });
      if (res.ok) return await res.json() as T;
      if (attempt === 2 || ![429, 502, 503, 504].includes(res.status)) throw new Error("Partner API HTTP " + res.status);
      const retry = Number(res.headers.get("Retry-After") ?? 2 ** attempt);
      await new Promise(resolve => setTimeout(resolve, Math.min(5, Math.max(0, Number.isFinite(retry) ? retry : 1)) * 1000));
    }
    throw new Error("Request failed");
  }
  async *products(q = ""): AsyncGenerator<Product> {
    let offset = 0;
    while (true) {
      const page = await this.request<Page<Product>>("GET", "/products", { params: { q, limit: "100", offset: String(offset) } });
      yield* page.items;
      offset += page.items.length;
      if (!page.items.length || offset >= page.total) return;
    }
  }
}

