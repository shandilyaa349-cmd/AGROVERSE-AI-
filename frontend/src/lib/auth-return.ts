// Only known internal destinations and their supported query fields may be used after login.
const pages = new Set([
  "/ask", "/dashboard", "/settings", "/onboarding", "/trade-intelligence", "/approvals", "/shortlist",
  "/buyers", "/suppliers", "/rfqs", "/sourcing",
]);
const uuidPage = /^\/(products|companies|rfqs|orders)\/[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$/i;
const finderFields = new Set(["q", "category", "country", "hs", "quantity", "unit", "verification", "price", "view", "demo", "specification", "page"]);
const rfqFields = new Set(["compose", "title", "category", "hs_code", "quantity", "unit", "origin", "destination"]);

export function safeAuthReturn(value: string | null): string | null {
  if (!value || value.length > 2000 || !value.startsWith("/") || value.startsWith("//") || /[\\\u0000-\u001f]/.test(value)) return null;
  const url = new URL(value, "https://agroverse.invalid");
  if (url.origin !== "https://agroverse.invalid" || (!pages.has(url.pathname) && !uuidPage.test(url.pathname))) return null;
  const fields = url.pathname === "/buyers" || url.pathname === "/suppliers" ? finderFields
    : url.pathname === "/rfqs" ? rfqFields : null;
  const inquiry = /^\/(products|companies)\//.test(url.pathname);
  for (const [key, entry] of url.searchParams) {
    if (entry.length > 300 || (fields ? !fields.has(key) : !(inquiry && key === "draft" && entry === "1"))) return null;
  }
  if (url.hash && !(url.pathname === "/dashboard" && url.hash === "#product-manager")
      && !(inquiry && url.hash === "#inquiry")) return null;
  return value;
}
