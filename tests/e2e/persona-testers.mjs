import fs from "node:fs";
import path from "node:path";
import { chromium } from "playwright";

const FRONTEND_URL = process.env.E2E_FRONTEND_URL || "http://127.0.0.1:3001";
const BACKEND_URL = process.env.E2E_BACKEND_URL || "http://127.0.0.1:8001";
const OLLAMA_URL = process.env.OLLAMA_BASE_URL || "http://127.0.0.1:11434";
const OLLAMA_MODEL = process.env.OLLAMA_MODEL || "llama3.2:3b";
const OUT_DIR = path.resolve("screenshots/personas");
const REPORT_PATH = path.resolve("PERSONA_QA_REPORT.md");

fs.mkdirSync(OUT_DIR, { recursive: true });

const PERSONAS = [
  {
    id: "iphone-se-supplier",
    name: "Aarav (iPhone SE · 375x667 · India Basmati Supplier)",
    viewport: { width: 375, height: 667 },
    fontScale: 1.0,
    routes: ["/", "/categories", "/products", "/rfqs"],
    goal: "Browse agricultural categories, filter rice products, and check RFQ submission flow on a small iPhone screen.",
  },
  {
    id: "pixel7-large-font-buyer",
    name: "Fatima (Pixel 7 · 412x915 · 150% Font · UAE Buyer)",
    viewport: { width: 412, height: 915 },
    fontScale: 1.5,
    routes: ["/", "/suppliers", "/buyers", "/ask"],
    goal: "Discover Indian suppliers and test the /ask research workspace with 150% accessibility font scaling.",
  },
  {
    id: "ipad-analyst",
    name: "Vikram (iPad Mini · 768x1024 · Trade Analyst)",
    viewport: { width: 768, height: 1024 },
    fontScale: 1.0,
    routes: ["/trade-intelligence", "/privacy", "/auth/login", "/admin"],
    goal: "Review trade intelligence, privacy controls, login form, and admin access boundary on tablet.",
  },
  {
    id: "android-hinglish-fpo",
    name: "Sunita (Small Android · 360x740 · Hindi/Hinglish FPO)",
    viewport: { width: 360, height: 740 },
    fontScale: 1.0,
    routes: ["/ask", "/auth/register", "/offline"],
    goal: "Test /ask with Hinglish input, onboarding form labels, and offline PWA fallback on a 360px phone.",
  },
];

async function askOllamaToReview(personaName, goal, findingsSummary) {
  try {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 90000);
    const resp = await fetch(`${OLLAMA_URL}/api/chat`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      signal: controller.signal,
      body: JSON.stringify({
        model: OLLAMA_MODEL,
        stream: false,
        options: { temperature: 0.1, num_predict: 120 },
        messages: [
          {
            role: "system",
            content:
              "You are a mobile QA persona tester. Given real DOM/console/network/layout telemetry from a browser run, summarize the top 2-3 real bugs or UX/a11y observations concisely in bullet points. Do not invent bugs not present in the telemetry.",
          },
          {
            role: "user",
            content: `Persona: ${personaName}\nGoal: ${goal}\nTelemetry:\n${JSON.stringify(findingsSummary, null, 2)}`,
          },
        ],
      }),
    });
    clearTimeout(timer);
    if (!resp.ok) return `Ollama HTTP ${resp.status} (deterministic checks still recorded).`;
    const data = await resp.json();
    return data?.message?.content?.trim() || "No AI comment returned.";
  } catch (err) {
    return `Ollama review skipped (${err?.name || "error"}; deterministic checks recorded).`;
  }
}

async function auditPage(page, persona, route) {
  const url = `${FRONTEND_URL}${route}`;
  const consoleErrors = [];
  const failedRequests = [];

  const onConsole = (msg) => {
    if (msg.type() === "error") consoleErrors.push(msg.text().slice(0, 200));
  };
  const onResponse = (res) => {
    if (res.status() >= 500) {
      failedRequests.push(`${res.status()} ${res.url()}`);
    }
  };
  page.on("console", onConsole);
  page.on("response", onResponse);

  let httpStatus = null;
  let navError = null;
  try {
    const resp = await page.goto(url, { waitUntil: "domcontentloaded", timeout: 25000 });
    httpStatus = resp ? resp.status() : null;
    await page.waitForTimeout(800);
    if (persona.fontScale !== 1.0) {
      await page.evaluate((scale) => {
        document.documentElement.style.fontSize = `${16 * scale}px`;
      }, persona.fontScale);
      await page.waitForTimeout(250);
    }
  } catch (err) {
    navError = String(err?.message || err);
  }

  const domAudit = await page.evaluate(() => {
    const overflowPx = Math.max(
      0,
      document.documentElement.scrollWidth - window.innerWidth
    );
    const brokenImages = Array.from(document.querySelectorAll("img"))
      .filter((img) => img.complete && img.naturalWidth === 0)
      .map((img) => img.getAttribute("src") || "(no-src)");
    const imagesMissingAlt = Array.from(document.querySelectorAll("img"))
      .filter((img) => img.getAttribute("alt") === null)
      .length;
    const unlabeledButtons = Array.from(document.querySelectorAll("button"))
      .filter((b) => {
        const text = (b.textContent || "").trim();
        const aria = (b.getAttribute("aria-label") || "").trim();
        const title = (b.getAttribute("title") || "").trim();
        return !text && !aria && !title;
      })
      .length;
    const unlabeledInputs = Array.from(document.querySelectorAll("input, select, textarea"))
      .filter((el) => {
        if (el.getAttribute("type") === "hidden") return false;
        const id = el.getAttribute("id");
        const hasLabel = id ? Boolean(document.querySelector(`label[for="${CSS.escape(id)}"]`)) : false;
        const aria = Boolean((el.getAttribute("aria-label") || el.getAttribute("aria-labelledby") || "").trim());
        const wrapped = Boolean(el.closest("label"));
        return !hasLabel && !aria && !wrapped;
      })
      .length;
    const hasMain = Boolean(document.querySelector("main"));
    const h1Count = document.querySelectorAll("h1").length;
    const h1Text = document.querySelector("h1")?.textContent?.trim()?.slice(0, 80) || "";
    const langAttr = document.documentElement.getAttribute("lang") || "";
    return {
      overflowPx,
      brokenImages,
      imagesMissingAlt,
      unlabeledButtons,
      unlabeledInputs,
      hasMain,
      h1Count,
      h1Text,
      langAttr,
    };
  });

  const safeRoute = route === "/" ? "home" : route.replace(/^\//, "").replace(/[^a-z0-9_-]+/gi, "_");
  const shotPath = path.join(OUT_DIR, `${persona.id}-${safeRoute}.png`);
  await page.screenshot({ path: shotPath, fullPage: false }).catch(() => {});

  page.off("console", onConsole);
  page.off("response", onResponse);

  return {
    route,
    httpStatus,
    navError,
    consoleErrors,
    failedRequests,
    ...domAudit,
    screenshot: path.relative(path.resolve("."), shotPath).replace(/\\/g, "/"),
  };
}

async function main() {
  const browser = await chromium.launch({ headless: true });
  const results = [];

  try {
    for (const persona of PERSONAS) {
      const context = await browser.newContext({
        viewport: persona.viewport,
        deviceScaleFactor: 1,
      });
      const page = await context.newPage();
      const routeFindings = [];

      for (const route of persona.routes) {
        routeFindings.push(await auditPage(page, persona, route));
      }

      // Interactive authenticated check on /ask for personas testing /ask
      let interactiveNote = null;
      if (persona.routes.includes("/ask")) {
        try {
          const tag = `${persona.id}-${Date.now().toString(36)}`;
          const regResp = await fetch(`${BACKEND_URL}/api/v1/auth/register`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              email: `persona.${tag}@example.com`,
              password: "StrongPassword#2026!",
              full_name: persona.name.slice(0, 60),
              org_name: `Persona Org ${tag}`,
              org_type: "buyer",
              country_code: "AE",
            }),
          });
          if (regResp.ok) {
            const tokens = await regResp.json();
            await page.goto(`${FRONTEND_URL}/`, { waitUntil: "domcontentloaded", timeout: 20000 });
            await page.evaluate(
              ({ a, r }) => {
                window.localStorage.setItem("agroverse_access_token", a);
                window.localStorage.setItem("agroverse_refresh_token", r);
              },
              { a: tokens.access_token, r: tokens.refresh_token }
            );
          }
          await page.goto(`${FRONTEND_URL}/ask`, { waitUntil: "domcontentloaded", timeout: 20000 });
          await page.waitForTimeout(1000);
          const composer = page.locator("textarea").first();
          const composerVisible = await composer.isVisible().catch(() => false);
          if (composerVisible) {
            await composer.fill("India se basmati rice ke suppliers aur HS 100630 check karo");
            const brainCount = await page.locator('select[aria-label="Local AI brain"] option').count().catch(() => 0);
            interactiveNote = `Authenticated /ask composer visible, Hinglish input accepted, Local AI brain options=${brainCount}.`;
          } else {
            interactiveNote = "ASK composer not visible even after sign-in.";
          }
        } catch (err) {
          interactiveNote = `Interactive /ask check error: ${err?.message || err}`;
        }
      }

      const aiSummary = await askOllamaToReview(persona.name, persona.goal, {
        routes: routeFindings,
        interactiveNote,
      });

      results.push({ persona, routeFindings, interactiveNote, aiSummary });
      await context.close();
    }
  } finally {
    await browser.close();
  }

  const lines = [
    "# AGROVERSE AI — Local AI Persona Tester Report",
    "",
    `- **Target:** \`${FRONTEND_URL}\``,
    `- **Local AI Reviewer:** Ollama \`${OLLAMA_MODEL}\` (\`${OLLAMA_URL}\`)`,
    `- **Run Time:** ${new Date().toISOString()}`,
    "",
  ];

  let totalIssues = 0;
  for (const r of results) {
    lines.push(`## ${r.persona.name}`);
    lines.push(`- **Goal:** ${r.persona.goal}`);
    if (r.interactiveNote) lines.push(`- **Interactive Check:** ${r.interactiveNote}`);
    lines.push("", "| Route | HTTP | Overflow (px) | Broken Imgs | Missing Alt | Unlabeled Btns | Unlabeled Inputs | 5xx | Console Errs | Screenshot |", "|---|---:|---:|---:|---:|---:|---:|---:|---:|---|");
    for (const f of r.routeFindings) {
      const routeIssues =
        (f.overflowPx > 2 ? 1 : 0) +
        f.brokenImages.length +
        f.imagesMissingAlt +
        f.unlabeledButtons +
        f.unlabeledInputs +
        f.failedRequests.length +
        f.consoleErrors.length;
      totalIssues += routeIssues;
      lines.push(
        `| \`${f.route}\` | ${f.httpStatus ?? "ERR"} | ${f.overflowPx} | ${f.brokenImages.length} | ${f.imagesMissingAlt} | ${f.unlabeledButtons} | ${f.unlabeledInputs} | ${f.failedRequests.length} | ${f.consoleErrors.length} | \`${f.screenshot}\` |`
      );
    }
    lines.push("", "**Local Ollama Persona Notes:**", "", r.aiSummary, "");
  }

  lines.unshift(`- **Total Deterministic Issues Flagged:** ${totalIssues}`);
  fs.writeFileSync(REPORT_PATH, lines.join("\n"), "utf8");
  console.log(JSON.stringify({ report: REPORT_PATH, personas: results.length, totalIssues }, null, 2));
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
