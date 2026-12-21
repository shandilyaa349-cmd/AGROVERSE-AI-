// Run with: node scripts/check_premium_quality.mjs
// Defaults to intercepting the candidate build. Set PREMIUM_TEST_URL to test a loopback server instead.
// Optional: PREMIUM_TEST_BUILD (frontend build directory), PREMIUM_TEST_BROWSER (executable).
import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { existsSync } from "node:fs";
import * as fs from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const require = createRequire(path.join(root, "tests/e2e/package.json"));
const { chromium } = require("playwright");
const staticMode = !process.env.PREMIUM_TEST_URL;
const base = new URL(process.env.PREMIUM_TEST_URL || "http://127.0.0.1:3055");
const frontend = path.join(root, "frontend");
const build = path.resolve(frontend, process.env.PREMIUM_TEST_BUILD || ".next-premium-check");
const publicDir = path.join(frontend, "public");
if (!build.startsWith(frontend + path.sep)) throw new Error("Build must be inside frontend.");
if (base.protocol !== "http:" || !["127.0.0.1", "localhost", "[::1]"].includes(base.hostname) ||
    base.username || base.password || base.pathname !== "/" || base.search || base.hash) {
  throw new Error("PREMIUM_TEST_URL must be a loopback HTTP origin.");
}

const product = {
  id: "fixture-rice", company_id: "fixture-company", organization_id: "fixture-org",
  title: "Synthetic Basmati Rice", category_slug: "rice", hs_code: "100630",
  variety_grade: "1121", description: "Synthetic listing for local UI checks.",
  origin_country: "IN", origin_state: "Punjab", destination_markets: ["AE"],
  moq: 25, unit: "mt", price_min_usd: 850, price_max_usd: 900,
  availability_status: "in_stock", certifications: [], moderation_status: "approved",
  is_demo: true, company_name: "Synthetic Rice Co", company_country: "IN",
  company_type: "supplier", company_verification_status: "unverified",
};
const company = {
  id: "fixture-company", organization_id: "fixture-org", display_name: "Synthetic Rice Co",
  company_type: "supplier", country: "IN", primary_categories: ["rice"], export_markets: [],
  verification_status: "unverified", moderation_status: "approved", is_demo: true,
};
const emptyPage = { items: [], total: 0, pages: 1 };
const identity = {
  user: { id: "fixture-user", full_name: "Synthetic Buyer", email: "buyer@example.invalid", is_active: true },
  org: { id: "fixture-org", name: "Synthetic Buyer Org", org_type: "buyer", country: "IN" },
  membership: { role: "buyer" },
};

// Unknown endpoints fail visibly so a changed contract cannot silently use live data.
function fixture(endpoint, method) {
  // This preview calculates routing locally and never starts an inference job.
  if (endpoint === "/ai-routing/preview" && method === "POST") return { reason: "Synthetic local-only routing" };
  if (method !== "GET" && method !== "OPTIONS") return undefined;
  if (method === "OPTIONS") return {};
  if (endpoint === "/auth/me") return identity;
  if (endpoint === "/products") return { ...emptyPage, items: [product], total: 1 };
  if (endpoint === "/products/fixture-rice") return product;
  if (endpoint === "/companies") return { ...emptyPage, items: [company], total: 1 };
  if (endpoint === "/regional/preferences") return { preferences: null };
  if (endpoint === "/regional/organization-address") return { address: null, can_edit: false };
  if (endpoint === "/market-workspace") return {
    filters: { commodity: "basmati", hs: "100630", origin: "IN", destination: "AE", include_demo: false },
    rows: [], compliance: [], disclaimer: "Synthetic market data for UI checks.",
  };
  if (endpoint === "/document-intelligence" || endpoint === "/research-reports") return emptyPage;
  if (endpoint === "/ai-workspace/overview") return { conversations: [], runs: [], shared_reports: [], recent_jobs: [] };
  if (endpoint === "/ai-providers") return { can_manage: false, providers: [], cloud_inference_enabled: false };
  if (endpoint === "/ai-routing/policy") return { config: {
    allowed_providers: [], default_model: "", fallbacks: [], custom_order: [], local_only: true,
    allow_private_cloud: false, comparison_enabled: false, timeout_seconds: 60, retry_limit: 0,
    daily_budget_usd: 0, monthly_budget_usd: 0, per_request_usd: 0, daily_requests: 0, daily_research_requests: 0,
  } };
  if (endpoint === "/ask/providers/status") return { ollama: { available: false }, local_only_ready: false };
  if (endpoint === "/account-workspace/organization") return {
    business_name: "Synthetic Buyer Org", country: "IN", commodities: ["rice"], markets: [],
    verification_status: "unverified", moderation_status: "approved", completion_fields: {},
    can_edit: false, focus: "buyer", verification_documents: [], draft: null, completed_at: null,
  };
  if (["/rfqs/public", "/rfqs", "/quotes", "/leads", "/inquiries"].includes(endpoint)) return emptyPage;
  if ([
    "/orders", "/orders/integrations", "/notifications", "/agent-memory",
    "/ask/conversations", "/ask/jobs", "/ask/monitors", "/ask/datasets", "/ask/vault",
    "/ask/browser/profiles", "/ask/documents", "/ask/contracts", "/ask/support-escalations",
    "/integrations", "/integrations/catalog", "/market-workspace/entries",
    "/ai-workspace/definitions", "/ai-workspace/schedules", "/research-reports/templates",
  ].includes(endpoint)) return [];
  return undefined;
}

// Stateful, synthetic ASK responses. No provider or external service is contacted.
function createAskFixture() {
  let conversation = null;
  let job = null;
  let retryAt = 0;
  let turn = 0;
  const messages = [];
  const now = () => new Date().toISOString();
  const finish = () => {
    if (job?.status === "running" && retryAt && Date.now() - retryAt > 700) {
      job = { ...job, status: "completed" };
      messages.push({ id: `fixture-answer-${turn}`, conversation_id: conversation.id, role: "assistant",
        content: "Synthetic rice finding [1].", provider_used: "Synthetic local model", job_id: job.id, created_at: now(),
        citations_json: [{ citation_numbers: [1], title: "Synthetic source", url: "https://example.invalid/rice" }] });
    }
  };
  return (endpoint, method, body) => {
    if (endpoint === "/ai-providers" && method === "GET") {
      const providers = [["gemini", "Google Gemini"], ["groq", "Groq"], ["nvidia", "NVIDIA"],
        ["openrouter", "OpenRouter"], ["ollama", "Ollama"]].map(([id, name]) => ({
        id, name, local: id === "ollama", enabled: true, configured: true, status: "connected",
        model: "fixture-" + id, models: [{ id: "fixture-" + id, name: "Fixture model", vision: false }],
      }));
      return { json: { can_manage: false, providers, cloud_inference_enabled: false } };
    }
    if (endpoint === "/ask/conversations" && method === "POST") {
      conversation = { id: "fixture-conversation", title: body.title, created_at: now(), updated_at: now() };
      return { json: conversation };
    }
    if (endpoint === "/ask/conversations" && method === "GET") return { json: conversation ? [conversation] : [] };
    if (endpoint === "/ask/conversations/fixture-conversation/messages") {
      finish();
      if (method === "GET") return { json: messages };
      if (method === "POST") {
        assert.equal(body.extra_params?.selected_provider, "ollama");
        turn++;
        const message = { id: `fixture-question-${turn}`, conversation_id: conversation.id, role: "user", content: body.content, created_at: now() };
        messages.push(message);
        job = { id: "fixture-job", conversation_id: conversation.id, mode: "auto", status: "running" };
        retryAt = 0;
        return { json: { message, job } };
      }
    }
    if (endpoint === "/ask/jobs/fixture-job/cancel" && method === "POST") {
      job = { ...job, status: "cancelled" }; return { json: job };
    }
    if (endpoint === "/ask/jobs/fixture-job/retry" && method === "POST") {
      job = { ...job, status: "running" }; retryAt = Date.now(); return { json: job };
    }
    if (endpoint === "/ask/jobs/fixture-job/events" && method === "GET") {
      finish();
      const data = JSON.stringify({ seq: 1, event_type: "evidence", payload_json: { tool: "ai_synthesis", delta: "Synthetic draft" } });
      const completed = job?.status === "completed"
        ? `id: 2\r\nevent: completed\r\ndata: ${JSON.stringify({ seq: 2, event_type: "completed" })}\r\n\r\n` : "";
      return { body: `id: 1\r\nevent: evidence\r\ndata: ${data}\r\n\r\n` + completed, contentType: "text/event-stream" };
    }
    if (endpoint === "/ask/jobs/fixture-job" && method === "GET") { finish(); return { json: job }; }
    if (endpoint === "/ask/jobs/fixture-job/results" && method === "GET") return { json: { job } };
    return null;
  };
}

const cases = [
  { route: "/", heading: "Agricultural trade intelligence, connected to sourcing.", keyboard: "home" },
  { route: "/products", heading: "Agricultural products", keyboard: "search" },
  { route: "/products/fixture-rice", heading: product.title, keyboard: "inquiry" },
  { route: "/dashboard", heading: /^(Organization dashboard|Welcome, Synthetic)/, authenticated: true },
  { route: "/shortlist", heading: "Favorites & Shortlist", authenticated: true, keyboard: "tab" },
  { route: "/ask", heading: "ASK AI", authenticated: true, keyboard: "ask",
    required: ["/ask/conversations", "/ask/providers/status"] },
  { route: "/trade-intelligence", heading: "Agricultural market research", authenticated: true, keyboard: "skip",
    required: ["/market-workspace", "/market-workspace/entries"] },
  { route: "/rfqs", heading: "RFQ & Sourcing Workspace", authenticated: true, keyboard: "skip",
    required: ["/rfqs", "/leads"] },
  { route: "/orders", heading: "Agreed orders", authenticated: true, keyboard: "skip",
    required: ["/orders", "/orders/integrations"] },
  { route: "/document-intelligence", heading: "Document Intelligence", authenticated: true, keyboard: "skip",
    required: ["/document-intelligence"] },
  { route: "/research-reports", heading: "Research Reports", authenticated: true, keyboard: "skip",
    required: ["/research-reports", "/ask/jobs"] },
  { route: "/ai-workspace", heading: "Overview", authenticated: true, keyboard: "skip",
    required: ["/ai-workspace/overview", "/ai-workspace/definitions", "/ai-workspace/schedules"] },
  { route: "/settings", heading: "Account settings", authenticated: true, keyboard: "skip",
    required: ["/account-workspace/organization", "/agent-memory"] },
];
const widths = [390, 768, 1440];
const routeArg = process.argv.find(arg => arg.startsWith("--route="))?.slice(8);
const widthArg = process.argv.find(arg => arg.startsWith("--width="))?.slice(8);
const selectedCases = routeArg ? cases.filter(test => test.route === routeArg) : cases;
const selectedWidths = widthArg ? widths.filter(width => String(width) === widthArg) : widths;
if (!selectedCases.length || !selectedWidths.length) throw new Error("Unknown route or width selection.");
const headers = {
  "access-control-allow-origin": base.origin,
  "access-control-allow-methods": "GET,POST,PATCH,DELETE,OPTIONS",
  "access-control-allow-headers": "Authorization,Content-Type,Idempotency-Key,X-Request-ID,*",
};

const mime = {
  ".html": "text/html; charset=utf-8", ".js": "text/javascript", ".css": "text/css",
  ".json": "application/json", ".txt": "text/plain", ".woff": "font/woff",
  ".woff2": "font/woff2", ".webp": "image/webp", ".png": "image/png",
  ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".svg": "image/svg+xml",
  ".ico": "image/x-icon", ".webmanifest": "application/manifest+json", ".rsc": "text/x-component",
};

// Resolve only regular files under the selected build or public directory.
async function readWithin(directory, relative) {
  if (!relative || relative.includes("\\") || relative.includes("\0")) return null;
  const candidate = path.resolve(directory, relative);
  if (!candidate.startsWith(directory + path.sep)) return null;
  try {
    const [realRoot, realFile] = await Promise.all([fs.realpath(directory), fs.realpath(candidate)]);
    if (!realFile.startsWith(realRoot + path.sep) || !(await fs.stat(realFile)).isFile()) return null;
    return { body: await fs.readFile(realFile), contentType: mime[path.extname(realFile).toLowerCase()] || "application/octet-stream" };
  } catch { return null; }
}

async function staticResponse(route, url, test) {
  let pathname;
  try { pathname = decodeURIComponent(url.pathname); } catch { return route.abort(); }
  let file;
  if (url.searchParams.has("_rsc") && pathname === test.route) {
    const slug = pathname === "/" ? "index" : pathname.slice(1);
    file = await readWithin(path.join(build, "server/app"), slug + ".rsc");
  } else if (pathname === "/_next/image") {
    const src = url.searchParams.get("url");
    if (!src || !src.startsWith("/") || src.startsWith("//") || src.includes("?") || src.includes("#")) return route.abort();
    file = await readWithin(publicDir, src.slice(1));
  } else if (pathname.startsWith("/_next/static/")) {
    file = await readWithin(build, pathname.slice("/_next/".length));
  } else if (route.request().isNavigationRequest() && pathname === test.route) {
    const slug = pathname === "/" ? "index" : pathname.slice(1);
    file = await readWithin(path.join(build, "server/app"), slug + ".html") ||
      await readWithin(path.join(build, "server/app"), slug + "/index.html");
  } else {
    file = await readWithin(publicDir, pathname.slice(1));
  }
  if (!file) return route.fulfill({ status: 404, body: "Static fixture file not found" });
  return route.fulfill({ status: 200, ...file });
}

async function checkOverflow(page) {
  const size = await page.evaluate(() => ({
    viewport: window.innerWidth,
    document: document.documentElement.scrollWidth,
    body: document.body.scrollWidth,
  }));
  if (Math.max(size.document, size.body) > size.viewport + 1) {
    const offenders = await page.evaluate(() => [...document.querySelectorAll("body *")]
      .filter(el => el.getBoundingClientRect().right > window.innerWidth + 1)
      .slice(0, 5).map(el => ({ tag: el.tagName, class: String(el.className).slice(0, 120),
        right: Math.round(el.getBoundingClientRect().right) })));
    assert.fail(`Horizontal overflow: ${JSON.stringify(size)}; elements=${JSON.stringify(offenders)}`);
  }
}

async function checkKeyboard(page, kind) {
  if (kind === "ask") {
    const input = page.locator("#ask-goal");
    await input.focus();
    await page.keyboard.type("Research basmati rice");
    await page.keyboard.press("Shift+Enter");
    assert.equal(await input.inputValue(), "Research basmati rice\n");
    const model = page.locator(".ask-model-panel > summary");
    await model.focus();
    await page.keyboard.press("Enter");
    const modelSelect = page.getByRole("combobox", { name: "AI model" });
    await modelSelect.waitFor();
    await modelSelect.locator('option[value="ollama|fixture-ollama"]').waitFor({ state: "attached" });
    for (const name of ["Google Gemini", "Groq", "NVIDIA", "OpenRouter", "Ollama"]) {
      assert.ok(await modelSelect.locator(`optgroup[label^="${name}"]`).count());
    }
    await modelSelect.selectOption("gemini|fixture-gemini");
    await page.getByText(/Cloud inference is blocked/).waitFor();
    await modelSelect.selectOption("ollama|fixture-ollama");
    const history = page.getByRole("searchbox", { name: "Search conversations and saved research" });
    const mobileSidebar = page.getByRole("button", { name: "Open conversation sidebar" });
    if (await mobileSidebar.isVisible()) await mobileSidebar.click();
    await history.fill("basmati");
    if (await mobileSidebar.isVisible()) await page.keyboard.press("Escape");
    else await history.fill("");
    await model.press("Enter");
    await input.fill("Research basmati rice");
    await page.getByRole("button", { name: "Send question" }).click();
    await page.getByText("Synthetic draft", { exact: true }).waitFor();
    const sampleMs = Number(process.env.PREMIUM_ASK_SAMPLE_MS || 0);
    if (sampleMs > 0 && sampleMs <= 30000) {
      const counts = { events: 0, status: 0 };
      const count = request => {
        const pathname = new URL(request.url()).pathname;
        if (pathname.endsWith("/ask/jobs/fixture-job/events")) counts.events++;
        else if (pathname.endsWith("/ask/jobs/fixture-job")) counts.status++;
      };
      page.on("request", count);
      await page.waitForTimeout(sampleMs);
      page.off("request", count);
      console.log(JSON.stringify({ askSampleMs: sampleMs, ...counts }));
    }
    await page.getByRole("button", { name: "Stop research" }).click();
    await page.getByRole("button", { name: "Retry", exact: true }).last().click();
    await page.getByText("Synthetic rice finding", { exact: false }).first().waitFor({ timeout: 15000 });
    const source = page.getByRole("link", { name: /Synthetic source/ }).first();
    assert.equal(await source.getAttribute("href"), "https://example.invalid/rice");
    await page.getByRole("button", { name: "Copy answer" }).click();
    await page.getByRole("button", { name: "Copied" }).waitFor();
    await page.reload({ waitUntil: "domcontentloaded" });
    await page.getByText("Synthetic rice finding", { exact: false }).first().waitFor();
    await page.locator("#ask-goal").fill("What about the destination?");
    await page.getByRole("button", { name: "Send question" }).click();
    await page.getByText("What about the destination?", { exact: true }).waitFor();
  } else if (kind === "skip") {
    const skip = page.getByRole("link", { name: "Skip to main content" });
    await skip.focus();
    await page.keyboard.press("Enter");
    assert.equal(new URL(page.url()).hash, "#main-content");
  } else if (kind === "home") {
    const button = page.getByRole("button", { name: "Marketplace search" });
    await button.focus();
    await page.keyboard.press("Space");
    assert.equal(await button.getAttribute("aria-pressed"), "true");
    await page.locator("#home-query").focus();
    await page.keyboard.type("rice");
    assert.equal(await page.locator("#home-query").inputValue(), "rice");
  } else if (kind === "search") {
    const input = page.locator("#filter-q");
    if (!(await input.isVisible())) {
      const filters = page.getByRole("button", { name: /Filters/ }).first();
      await filters.focus();
      await page.keyboard.press("Space");
      console.warn("  Search is behind the filter panel at this viewport.");
    }
    await input.focus();
    await page.keyboard.type("rice");
    assert.equal(await input.inputValue(), "rice");
    await page.getByRole("heading", { name: product.title }).waitFor();
  } else if (kind === "inquiry") {
    const link = page.getByRole("link", { name: "Go to inquiry" });
    if (await link.isVisible()) {
      await link.focus();
      await page.keyboard.press("Enter");
      assert.equal(new URL(page.url()).hash, "#product-inquiry");
    } else {
      console.warn("  Desktop inquiry shortcut is absent; checking the sign-in action.");
      const signIn = page.getByRole("link", { name: "Sign In to Send Inquiry" });
      await signIn.focus();
      assert.ok(await signIn.evaluate(el => document.activeElement === el));
    }
    assert.equal(await page.locator("#product-inquiry").count(), 1);
  } else if (kind === "tab") {
    const tab = page.getByRole("tab", { name: "Products", exact: true });
    await tab.focus();
    await page.keyboard.press("Enter");
    assert.equal(await tab.getAttribute("aria-selected"), "true");
  } else {
    const action = page.getByRole("link", { name: "Post an RFQ" }).first();
    await action.focus();
    assert.ok(await action.evaluate(el => document.activeElement === el));
    await page.keyboard.press("Tab");
    assert.ok(await page.evaluate(() => document.activeElement !== document.body));
  }
}

async function main() {
  if (staticMode && !(await readWithin(build, "BUILD_ID"))) {
    throw new Error(`Candidate build is incomplete or missing: ${build}`);
  }
  const runnableCases = [];
  let skipped = 0;
  for (const test of selectedCases) {
    const slug = test.route === "/" ? "index" : test.route.slice(1);
    const html = !staticMode || await readWithin(path.join(build, "server/app"), slug + ".html") ||
      await readWithin(path.join(build, "server/app"), slug + "/index.html");
    if (html) runnableCases.push(test);
    else {
      skipped += selectedWidths.length;
      console.warn(`SKIP ${test.route}: no prerendered HTML in candidate build.`);
    }
  }
  if (!runnableCases.length) throw new Error("No selected routes have static HTML.");
  const edge = "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe";
  const executablePath = process.env.PREMIUM_TEST_BROWSER || (existsSync(edge) ? edge : undefined);
  const browser = await chromium.launch({ executablePath, headless: true });
  let passed = 0;
  let unmockedCount = 0;
  const failures = [];
  try {
    for (const width of selectedWidths) {
      for (const test of runnableCases) {
        const context = await browser.newContext({
          viewport: { width, height: 850 }, serviceWorkers: "block",
        });
        const errors = [];
        const unexpected = new Set();
        const unmocked = new Set();
        const mocked = new Set();
        const askFixture = test.route === "/ask" ? createAskFixture() : null;
        let authenticatedRequest = false;
        let page;
        try {
          await context.addInitScript(({ authenticated, ask }) => {
            localStorage.setItem("agroverse_analytics_consent", "denied");
            if (authenticated) localStorage.setItem("agroverse_access_token", "synthetic-access");
            if (ask) Object.defineProperty(navigator, "clipboard", { value: { writeText: async () => {} }, configurable: true });
          }, { authenticated: Boolean(test.authenticated), ask: test.route === "/ask" });
          await context.routeWebSocket("**/*", socket => socket.close());
          await context.route("**/*", async route => {
            const request = route.request();
            const url = new URL(request.url());
            const api = url.pathname.match(/^\/api\/(?:v1\/)?(.*)$/);
            if (api) {
              // Keep /ask distinct from ordinary v1 endpoints.
              const endpoint = "/" + api[1];
              if (endpoint === "/auth/me" && request.method() === "GET") authenticatedRequest = true;
              const askResponse = askFixture?.(endpoint, request.method(), request.postDataJSON());
              if (askResponse) {
                mocked.add(endpoint);
                return route.fulfill({ ...askResponse, headers });
              }
              const data = fixture(endpoint, request.method());
              if (data === undefined) {
                unmocked.add(`${request.method()} ${url.pathname}`);
                return route.fulfill({ status: 501, json: { detail: "Missing synthetic fixture" }, headers });
              }
              await route.fulfill({ status: 200, json: data, headers });
              if (request.method() !== "OPTIONS") mocked.add(endpoint);
              return;
            }
            if (url.origin !== base.origin) {
              unexpected.add(`Blocked external origin ${url.origin}`);
              return route.abort();
            }
            if (staticMode) {
              if (!["GET", "HEAD"].includes(request.method())) {
                unexpected.add(`Blocked static request ${request.method()} ${url.pathname}`);
                return route.abort();
              }
              if (request.headers()["next-router-prefetch"]) {
                return route.fulfill({ status: 204 });
              }
              return staticResponse(route, url, test);
            }
            // Only local documents and framework/static assets may reach the dev server.
            const documentRoute = request.isNavigationRequest() && url.pathname === test.route;
            const asset = /^\/(?:_next\/|_vinext\/|@vite\/|@id\/|@fs\/|src\/|node_modules\/|brand\/|thumbs\/|icons\/)/.test(url.pathname) ||
              /^\/[^/]+\.(?:webp|png|jpe?g|svg|ico|woff2?|css|js|webmanifest)$/.test(url.pathname);
            if (url.pathname === "/_next/image" || url.pathname === "/_vinext/image") {
              const src = url.searchParams.get("url");
              if (!src || !/^\/(?:brand\/|thumbs\/|icons\/|[\w.-]+\.(?:webp|png|jpe?g|svg)$)/i.test(src) ||
                  src.includes("..") || src.includes("\\")) {
                unexpected.add("Blocked non-local image optimizer request");
                return route.abort();
              }
            }
            if (["GET", "HEAD"].includes(request.method()) && (documentRoute || asset)) return route.continue();
            // Framework prefetches are unnecessary for these checks.
            if (request.method() === "GET" && (url.searchParams.has("_rsc") || request.headers()["next-router-prefetch"])) {
              return route.fulfill({ status: 204 });
            }
            unexpected.add(`Blocked local request ${request.method()} ${url.pathname}`);
            return route.abort();
          });
          page = await context.newPage();
          page.setDefaultTimeout(10000);
          page.on("pageerror", error => errors.push(error.message));
          const response = await page.goto(base.origin + test.route, { waitUntil: "domcontentloaded", timeout: 90000 });
          assert.ok(response?.ok(), `Document status ${response?.status()}`);
          await page.getByRole("heading", { name: test.heading, exact: true }).first().waitFor({ timeout: 20000 });
          if (test.authenticated) {
            const deadline = Date.now() + 12000;
            while (!authenticatedRequest && Date.now() < deadline) await new Promise(resolve => setTimeout(resolve, 100));
            assert.ok(authenticatedRequest, "Synthetic session was not hydrated");
          }
          if (test.required) {
            const deadline = Date.now() + 12000;
            while (test.required.some(endpoint => !mocked.has(endpoint)) && !unmocked.size && Date.now() < deadline) {
              await new Promise(resolve => setTimeout(resolve, 100));
            }
            if (unmocked.size) throw new Error("Missing synthetic API fixtures");
            const missing = test.required.filter(endpoint => !mocked.has(endpoint));
            assert.deepEqual(missing, [], "Expected mock requests were not exercised");
          }
          if (test.route === "/dashboard") await page.getByRole("heading", { name: "Quick actions" }).waitFor();
          if (test.route === "/products") await page.getByRole("heading", { name: product.title }).waitFor({ timeout: 15000 });
          await page.evaluate(() => document.fonts.ready);
          await checkOverflow(page);
          await checkKeyboard(page, test.keyboard);
          await checkOverflow(page);
          assert.deepEqual(errors, [], "Uncaught page errors");
          assert.deepEqual([...unexpected], [], "Unexpected network requests");
          if (unmocked.size) throw new Error("Missing synthetic API fixtures");
          console.log(`PASS ${width}px ${test.route}`);
          passed++;
        } catch (error) {
          const inputs = await page?.locator("input:visible, textarea:visible").evaluateAll(elements =>
            elements.map(el => ({ id: el.id, placeholder: el.getAttribute("placeholder"), label: el.getAttribute("aria-label") }))
          ).catch(() => []);
          const headings = await page?.getByRole("heading").allTextContents().catch(() => []);
          const detail = `${width}px ${test.route}: ${error.message}; headings=${JSON.stringify(headings)}; visible inputs=${JSON.stringify(inputs)}; page errors=${JSON.stringify(errors)}; network=${JSON.stringify([...unexpected])}; unmocked=${JSON.stringify([...unmocked])}`;
          failures.push(detail);
          if (unmocked.size) unmockedCount++;
          console.error(unmocked.size ? "UNMOCKED" : "FAIL", detail);
        } finally {
          await context.close();
        }
      }
    }
  } finally {
    await browser.close();
  }
  console.log(`PASS ${passed}; FAIL ${failures.length - unmockedCount}; UNMOCKED ${unmockedCount}; SKIP ${skipped} (route/viewport checks).`);
  if (failures.length) process.exitCode = 1;
}

main().catch(error => { console.error(error.message); process.exitCode = 1; });
