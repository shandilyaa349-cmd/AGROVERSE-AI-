/**
 * Standalone TypeScript SDK for the AGROVERSE AI Company Intelligence API.
 * Compatible with Node 20+, Next.js, Expo, and Cloudflare Workers.
 */

export interface ClientConfig {
  baseUrl: string;
  accessToken: string;
}

export class AgroverseIntelClient {
  private readonly baseUrl: string;
  private readonly token: string;

  constructor(config: ClientConfig) {
    this.baseUrl = config.baseUrl.replace(/\/+$/, "");
    this.token = config.accessToken;
  }

  private async request<T>(path: string, init: RequestInit = {}): Promise<T> {
    const res = await fetch(`${this.baseUrl}${path}`, {
      ...init,
      headers: {
        Accept: "application/json",
        "Content-Type": "application/json",
        Authorization: `Bearer ${this.token}`,
        ...(init.headers || {}),
      },
    });
    if (!res.ok) {
      throw new Error(`AGROVERSE API HTTP ${res.status}: ${await res.text()}`);
    }
    return (await res.json()) as T;
  }

  providersStatus() {
    return this.request<Record<string, unknown>>("/api/v1/company-intelligence/providers/status");
  }

  statsOverview() {
    return this.request<Record<string, unknown>>("/api/v1/company-intelligence/stats/overview");
  }

  listCompanies(params: Record<string, string | number | boolean | undefined> = {}) {
    const qs = new URLSearchParams();
    for (const [k, v] of Object.entries(params)) {
      if (v !== undefined) qs.set(k, String(v));
    }
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return this.request<Record<string, unknown>>(`/api/v1/company-intelligence/companies${suffix}`);
  }

  discover(input: { query: string; country?: string; limit?: number; persist?: boolean }) {
    return this.request<Record<string, unknown>>("/api/v1/company-intelligence/discover", {
      method: "POST",
      body: JSON.stringify(input),
    });
  }

  matchSupplyToBuyers(input: {
    product: string;
    destination_country?: string;
    hs_code?: string;
    quantity_mt?: number;
    limit?: number;
  }) {
    return this.request<Record<string, unknown>>("/api/v1/company-intelligence/match-supply-demand", {
      method: "POST",
      body: JSON.stringify(input),
    });
  }

  listDemand(params: { product?: string; destination_country?: string; limit?: number } = {}) {
    const qs = new URLSearchParams();
    if (params.product) qs.set("product", params.product);
    if (params.destination_country) qs.set("destination_country", params.destination_country);
    if (params.limit) qs.set("limit", String(params.limit));
    return this.request<Record<string, unknown>>(`/api/v1/company-intelligence/demand?${qs.toString()}`);
  }

  validateEmail(email: string, checkDns = true) {
    return this.request<Record<string, unknown>>("/api/v1/company-intelligence/contacts/validate-email", {
      method: "POST",
      body: JSON.stringify({ email, check_dns: checkDns }),
    });
  }

  saveToCrm(companyId: string) {
    return this.request<Record<string, unknown>>(
      `/api/v1/company-intelligence/companies/${encodeURIComponent(companyId)}/save-to-crm`,
      { method: "POST" }
    );
  }
}
