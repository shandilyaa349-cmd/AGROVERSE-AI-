import { APIRequestContext, expect } from '@playwright/test';

export const BACKEND_URL = process.env.E2E_BACKEND_URL || 'http://127.0.0.1:8000';
export const API_BASE = `${BACKEND_URL}/api/v1`;
export const FRONTEND_URL = process.env.E2E_FRONTEND_URL || 'http://127.0.0.1:3000';

export interface AuthSession {
  access_token: string;
  refresh_token: string;
  user: { id: string; email: string; full_name: string; global_role?: string };
  org: { id: string; name: string; org_type?: string };
  membership?: { role: string };
}

export function uniqueEmail(prefix: string): string {
  const suffix = `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
  return `${prefix}-${suffix}@agroverse-e2e.org`;
}

export async function registerUser(
  request: APIRequestContext,
  opts: {
    email: string;
    password: string;
    fullName: string;
    orgName: string;
    orgType: 'buyer' | 'supplier';
    countryCode?: string;
  }
): Promise<AuthSession> {
  const res = await request.post(`${API_BASE}/auth/register`, {
    data: {
      email: opts.email,
      password: opts.password,
      full_name: opts.fullName,
      org_name: opts.orgName,
      org_type: opts.orgType,
      country_code: opts.countryCode || (opts.orgType === 'supplier' ? 'IN' : 'AE'),
    },
  });
  expect(res.status(), `Register failed: ${await res.text()}`).toBe(201);
  return (await res.json()) as AuthSession;
}

const sessionCache = new Map<string, AuthSession>();

const configuredDemoPassword = process.env.E2E_DEMO_PASSWORD;
if (!configuredDemoPassword) {
  throw new Error('E2E_DEMO_PASSWORD must be set to the development seed password before running Playwright.');
}
export const DEMO_PASSWORD = configuredDemoPassword;

export async function loginUser(
  request: APIRequestContext,
  email: string,
  password: string,
  opts?: { skipCache?: boolean }
): Promise<AuthSession> {
  if (!opts?.skipCache && sessionCache.has(email)) {
    return sessionCache.get(email)!;
  }
  const res = await request.post(`${API_BASE}/auth/login`, {
    data: { email, password },
  });
  expect(res.status(), `Login failed: ${await res.text()}`).toBe(200);
  const session = (await res.json()) as AuthSession;
  if (!opts?.skipCache) {
    sessionCache.set(email, session);
  }
  return session;
}

export function authHeaders(token: string): Record<string, string> {
  return { Authorization: `Bearer ${token}` };
}
