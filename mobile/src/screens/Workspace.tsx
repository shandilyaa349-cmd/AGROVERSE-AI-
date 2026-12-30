import React, { useRef, useState } from "react";
import { Alert, Linking } from "react-native";
import { useLocalSearchParams, useRouter } from "expo-router";
import { Button, Card, Field, Gate, Heading, Label, Screen, State, confirmAction, errorText, useResource } from "../components/ui";
import { useApp } from "../state/AppState";
import { trade } from "../lib/api";
import { api, clearSession } from "../lib/session";
import { externalUrl, formatDate, formatMoney, locales, type Theme } from "../lib/core";
import { Upload } from "../components/Upload";
import { disableLocalNotifications, enableLocalNotifications, localNotificationsEnabled, testLocalNotification } from "../lib/notifications";
const sections = ["quotations", "orders", "shipments", "shortlist", "intelligence", "notifications", "documents", "profile", "settings"] as const;
export function MoreScreen() {
  const router = useRouter(); const { words, session } = useApp();
  const titles: Record<string, string> = { orders: words.orders, shipments: words.shipments, shortlist: words.shortlist,
    intelligence: words.intelligence, notifications: words.notifications, profile: words.profile, settings: words.settings, documents: "Document library" };
  return <Screen title={words.more} subtitle="Workspace tools and account settings.">
    {sections.filter(s => session || ["settings", "profile"].includes(s)).map(s => <Button key={s} secondary label={titles[s] || s}
      onPress={() => router.push({ pathname: "/workspace/[section]", params: { section: s } })} />)}
    {!session && <Button label={words.signIn} onPress={() => router.push("/auth")} />}
  </Screen>;
}
function Settings() {
  const { theme, setTheme, locale, setLocale, session, signOut } = useApp(); const router = useRouter();
  return <><Card><Heading>Appearance</Heading>{(["system", "light", "dark"] as Theme[]).map(t =>
    <Button key={t} secondary={theme !== t} label={t + (theme === t ? " ✓" : "")} onPress={() => setTheme(t)} />)}</Card>
    <Card><Heading>Language</Heading>{locales.map(l => <Button key={l.code} secondary={locale !== l.code} label={l.name + (locale === l.code ? " ✓" : "")} onPress={() => setLocale(l.code)} />)}
      <Label muted>Navigation is translated. Trade forms and source content may remain in English.</Label></Card>
    {session && <LocalNotifications />}
    {session && <Button secondary label="Account privacy and deletion" onPress={() => router.push({ pathname: "/workspace/[section]", params: { section: "privacy" } })} />}
    {session && <Button secondary label="Sign out" onPress={() => confirmAction("Sign out?", "Your local session will be cleared.", () => void signOut().then(() => router.replace("/")).catch(() => router.replace("/")))} />}
  </>;
}
function AccountPrivacy() {
  const router = useRouter();
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const submitting = useRef(false);
  async function deleteAccount() {
    if (!password || submitting.current) return;
    submitting.current = true; setBusy(true); setError("");
    try {
      const result = await trade.deleteAccount(password);
      setPassword("");
      await clearSession().catch(() => undefined);
      router.replace("/");
      Alert.alert("Account deleted", result.retention_notice || "Your account has been deactivated. Required records may be retained.");
    } catch (e) {
      setPassword("");
      setError(errorText(e) + " If the connection failed, check your account status before trying again.");
    } finally { submitting.current = false; setBusy(false); }
  }
  return <Card><Heading>Delete your account</Heading>
    <Label>Deleting deactivates your account and removes active personal identifiers. Required trade and audit records and backups may be retained under applicable retention rules.</Label>
    <Field label="Current password" value={password} onChangeText={setPassword} secureTextEntry
      autoComplete="current-password" autoCapitalize="none" maxLength={128} editable={!busy} />
    {error ? <State error={error} /> : null}
    <Button label={busy ? "Deleting account…" : "Review account deletion"} disabled={!password || busy} onPress={() =>
      Alert.alert("Delete account?", "This deactivates your account. Required trade and audit records may remain.", [
        { text: "Cancel", style: "cancel" }, { text: "Delete account", style: "destructive", onPress: () => void deleteAccount() }
      ])} />
  </Card>;
}
function LocalNotifications() {
  const state = useResource(localNotificationsEnabled, []); const [error, setError] = useState(""); const [notice, setNotice] = useState("");
  function run(action: () => Promise<void>, success: string) {
    setError(""); setNotice("");
    void action().then(() => { setNotice(success); state.retry(); }).catch(e => setError(errorText(e)));
  }
  return <Card><Heading>Device notifications</Heading><Label muted>Remote push is disabled. Local tests contain no private information.</Label>
    <State loading={state.loading} error={state.error || error} retry={state.retry} />
    <Button secondary label={state.data ? "Disable local notifications" : "Enable local notifications"}
      onPress={() => run(state.data ? disableLocalNotifications : enableLocalNotifications, "Preference saved.")} />
    {state.data && <Button secondary label="Send local test notification" onPress={() => run(testLocalNotification, "Local test scheduled.")} />}
    {notice ? <Label>{notice}</Label> : null}</Card>;
}
function Orders() {
  const router = useRouter(); const data = useResource(trade.orders, []);
  return <><State loading={data.loading} error={data.error} retry={data.retry} empty={data.data?.length === 0 ? "No agreed orders yet." : undefined} />
    {data.data?.map(o => <Card key={o.id}><Heading>Order {o.id.slice(0, 8)}</Heading><Label>{o.status} · {o.quantity} {o.unit}</Label>
      <Button secondary label="View order" onPress={() => router.push({ pathname: "/record/[kind]/[id]", params: { kind: "order", id: o.id } })} /></Card>)}</>;
}
function Quotations() {
  const router = useRouter(); const { locale } = useApp(); const data = useResource(trade.myQuotes, []);
  return <><State loading={data.loading} error={data.error} retry={data.retry} empty={data.data?.items.length === 0 ? "No quotations yet." : undefined} />
    {data.data?.items.map(q => <Card key={q.id}><Heading>{q.supplier_company_name || "Quotation"}</Heading>
      <Label>{formatMoney(q.unit_price, q.currency, locale)} · {q.quantity_offered} {q.unit}</Label><Label muted>{q.status}</Label>
      <Button secondary label="Open RFQ" onPress={() => router.push({ pathname: "/record/[kind]/[id]", params: { kind: "rfq", id: q.rfq_id } })} /></Card>)}
    {data.data && data.data.total > 20 && <Label muted>Showing the latest 20 quotations.</Label>}</>;
}
function Shipments() {
  const router = useRouter(); const data = useResource(trade.shipments, []);
  return <><State loading={data.loading} error={data.error} retry={data.retry} empty={data.data?.items.length === 0 ? "No shipments recorded." : undefined} />
    {data.data?.items.map(s => <Card key={s.id}><Heading>{s.commodity || "Shipment"}</Heading><Label>{s.status} · {s.quantity} {s.unit}</Label>
      <Button secondary label="View timeline" onPress={() => router.push({ pathname: "/record/[kind]/[id]", params: { kind: "shipment", id: s.id } })} /></Card>)}
    {data.data && data.data.total > 50 && <Label muted>Showing the first 50 shipments.</Label>}</>;
}
function Shortlist() {
  const data = useResource(trade.leads, []); const [error, setError] = useState("");
  return <><State loading={data.loading} error={data.error} retry={data.retry} empty={data.data?.length === 0 ? "Save a supplier from its profile to build your shortlist." : undefined} />
    <State error={error} />{data.data?.map(l => <Card key={l.id}><Heading>{l.target_title || l.target_type}</Heading>
      <Button secondary label="Remove" onPress={() => confirmAction("Remove saved record?", "This removes it from your shortlist.", () =>
        void trade.removeLead(l.id).then(data.retry).catch(e => setError(errorText(e))))} /></Card>)}</>;
}
function Notifications() {
  const data = useResource(trade.notifications, []); const [error, setError] = useState(""); const { locale } = useApp();
  return <><State loading={data.loading} error={data.error} retry={data.retry} empty={data.data?.length === 0 ? "No notifications." : undefined} />
    <State error={error} />{data.data?.map(n => <Card key={n.id}><Heading>{n.title || "Workspace update"}</Heading>
      <Label>{n.body || ""}</Label><Label muted>{formatDate(n.created_at, locale)} · {n.is_read ? "Read" : "Unread"}</Label>
      {!n.is_read && <Button secondary label="Mark read" onPress={() => void trade.read(n.id).then(data.retry).catch(e => setError(errorText(e)))} />}</Card>)}</>;
}
function Intelligence() {
  const [origin, setOrigin] = useState("IN"); const [destination, setDestination] = useState("AE");
  const [hs, setHs] = useState("100630"); const [filter, setFilter] = useState({ origin, destination, hs });
  const [intelQuery, setIntelQuery] = useState("rice");
  const [intelCountry, setIntelCountry] = useState("GB");
  const [intelRole, setIntelRole] = useState("all");
  const [intelFilter, setIntelFilter] = useState({ q: "rice", country: "GB", role: "all" });
  const data = useResource(() => api<{ items: Record<string, unknown>[]; has_more: boolean }>("/api/v1/agri-data/trade?" + new URLSearchParams(filter)), [filter]);
  const intel = useResource(
    () => api<{ total: number; items: Array<{ id: string; name: string; country?: string | null; verification_state?: string; confidence_score?: number; lei?: string | null; cik?: string | null; website?: string | null; evidence?: Array<{ source_name: string; url: string }> }> }>(
      "/api/v1/company-intelligence/companies?" + new URLSearchParams({
        q: intelFilter.q,
        ...(intelFilter.country ? { country: intelFilter.country } : {}),
        ...(intelFilter.role !== "all" ? { role: intelFilter.role } : {}),
        limit: "15",
      })
    ),
    [intelFilter]
  );
  return <><Card><Heading>Company Intelligence Search</Heading>
    <Field label="Company or commodity" value={intelQuery} onChangeText={setIntelQuery} />
    <Field label="Country ISO-2 (optional)" value={intelCountry} onChangeText={v => setIntelCountry(v.toUpperCase().slice(0, 2))} />
    <Field label="Role (all / buyer / supplier / importer / exporter)" value={intelRole} onChangeText={v => setIntelRole(v.toLowerCase())} />
    <Button label="Search stored companies" onPress={() => setIntelFilter({ q: intelQuery.trim(), country: intelCountry.trim(), role: intelRole.trim() || "all" })} /></Card>
    <State loading={intel.loading} error={intel.error} retry={intel.retry} empty={intel.data?.items.length === 0 ? "No persisted company intelligence records match these filters." : undefined} />
    {intel.data?.items.map(c => <Card key={c.id}><Heading>{c.name}</Heading>
      <Label>{c.country || "—"} · {c.verification_state || "unverified"} · {c.confidence_score ?? 0}% confidence</Label>
      {(c.lei || c.cik) && <Label muted>{c.lei ? `LEI ${c.lei}` : `CIK ${c.cik}`}</Label>}
      {c.website && externalUrl(c.website) && <Button secondary label="Open website" onPress={() => void Linking.openURL(externalUrl(c.website!)!).catch(() => undefined)} />}
      {c.evidence?.[0]?.url && externalUrl(c.evidence[0].url) && <Button secondary label={`Evidence: ${c.evidence[0].source_name}`} onPress={() => { const u = c.evidence?.[0]?.url; if (u && externalUrl(u)) void Linking.openURL(externalUrl(u)!).catch(() => undefined); }} />}</Card>)}
    <Card><Heading>Trade Lane Observations</Heading><Field label="Origin code" value={origin} onChangeText={v => setOrigin(v.toUpperCase())} />
    <Field label="Destination code" value={destination} onChangeText={v => setDestination(v.toUpperCase())} />
    <Field label="HS code" value={hs} onChangeText={setHs} /><Button label="Apply filters" onPress={() => setFilter({ origin, destination, hs })} /></Card>
    <State loading={data.loading} error={data.error} retry={data.retry} empty={data.data?.items.length === 0 ? "No sourced observations for this trade lane." : undefined} />
    {data.data?.items.map((r, i) => <Card key={i}><Heading>{String(r.commodity || r.hs_code || "Trade observation")}</Heading>
      {Object.entries(r).filter(([k, v]) => v != null && ["year", "month", "reporting_year", "quantity", "volume", "unit", "value_usd", "currency", "reporter", "partner", "source", "retrieved_at", "flow", "is_demo", "license"].includes(k))
        .map(([k, v]) => <Label muted key={k}>{k.replace(/_/g, " ")} · {String(v)}</Label>)}
      {typeof r.source_url === "string" && externalUrl(r.source_url) && <Button secondary label="Open source" onPress={() => void Linking.openURL(externalUrl(String(r.source_url))!).catch(() => undefined)} />}</Card>)}</>;
}
function Profile() {
  const { session } = useApp();
  return <Card><Heading>{String(session?.org?.name || "Organization")}</Heading><Label>{String(session?.user?.full_name || "Account")}</Label>
    <Label muted>{String(session?.user?.email || "Profile details refresh after sign-in.")}</Label></Card>;
}
function Documents() {
  const data = useResource(trade.documents, []); const [error, setError] = useState(""); const router = useRouter();
  return <><Card><Heading>Upload private document</Heading><Upload onComplete={data.retry} /></Card>
    <State loading={data.loading} error={data.error} retry={data.retry} empty={data.data?.length === 0 ? "No documents uploaded." : undefined} />
    <State error={error} />{data.data?.map(d => <Card key={d.id}><Heading>{d.original_filename}</Heading><Label muted>{d.status}</Label>
      <Button secondary label="View passages" onPress={() => router.push({ pathname: "/record/[kind]/[id]", params: { kind: "document", id: d.id } })} />
      <Button secondary label="Delete document" onPress={() => confirmAction("Delete document?", "This removes the indexed document.", () =>
        void trade.deleteDocument(d.id).then(data.retry).catch(e => setError(errorText(e))))} /></Card>)}</>;
}
function Content({ section }: { section?: string }) {
  if (section === "settings") return <Settings />;
  if (section === "privacy") return <AccountPrivacy />;
  if (section === "orders") return <Orders />;
  if (section === "quotations") return <Quotations />;
  if (section === "shipments") return <Shipments />;
  if (section === "shortlist") return <Shortlist />;
  if (section === "notifications") return <Notifications />;
  if (section === "intelligence") return <Intelligence />;
  if (section === "profile") return <Profile />;
  if (section === "documents") return <Documents />;
  return <Label>Unknown workspace section.</Label>;
}
export function WorkspaceScreen() {
  const { section } = useLocalSearchParams<{ section: string }>();
  return <Screen title={section ? section[0]?.toUpperCase() + section.slice(1) : "Workspace"}>
    {section === "settings" ? <Content section={section} /> : <Gate><Content section={section} /></Gate>}
  </Screen>;
}
