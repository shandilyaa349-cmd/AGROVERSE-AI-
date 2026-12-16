import React, { useEffect, useRef, useState } from "react";
import { useLocalSearchParams, useRouter } from "expo-router";
import { Button, Card, Field, Gate, Heading, Label, Screen, State, confirmAction, errorText } from "../components/ui";
import { trade } from "../lib/api";
import type { RecordData } from "../lib/types";
import { loadLocalDraft, removeLocalDraft, saveLocalDraft } from "../lib/localDraft";
import { useApp } from "../state/AppState";
function Editor() {
  const params = useLocalSearchParams<{ title?: string; category?: string; hs?: string; origin?: string; draft?: string }>();
  const router = useRouter(); const { session } = useApp();
  const [form, setForm] = useState({ title: params.title || "", category_slug: params.category || "", hs_code: params.hs || "",
    quantity: "", unit: "mt", destination_country: "", origin_country_preference: params.origin || "", incoterm: "FOB", description: "", delivery_date: "" });
  const [draft, setDraft] = useState(params.draft || ""); const [step, setStep] = useState(1);
  const [busy, setBusy] = useState(false); const lock = useRef(false);
  const [error, setError] = useState(""); const [notice, setNotice] = useState("");
  useEffect(() => {
    if (!params.draft) return;
    let live = true;
    trade.drafts().then(rows => {
      const row = rows.find(r => r.id === params.draft);
      if (!row || row.published_rfq_id) throw new Error("Draft unavailable or already published.");
      if (live) setForm(prev => ({ ...prev, ...Object.fromEntries(Object.entries(row.data).filter(([, v]) => v != null).map(([k, v]) => [k, String(v)])) }));
    }).catch(e => { if (live) setError(errorText(e)); });
    return () => { live = false; };
  }, [params.draft]);
  function update(field: keyof typeof form, value: string) { setForm(p => ({ ...p, [field]: value })); setNotice(""); }
  function body(): RecordData {
    return Object.fromEntries(Object.entries(form).filter(([, v]) => v.trim() !== ""));
  }
  function valid() {
    if (form.title.trim().length < 4 || form.category_slug.trim().length < 2 || !Number.isFinite(Number(form.quantity)) ||
      Number(form.quantity) <= 0 || form.destination_country.trim().length < 2 || !form.unit.trim() || form.incoterm.trim().length < 2) {
      setError("Enter a title, category, positive quantity, unit, destination and trade term."); return false;
    }
    setError(""); return true;
  }
  async function save(publish: boolean) {
    if (lock.current || (publish && !valid())) return;
    lock.current = true; setBusy(true); setError(""); setNotice("");
    try {
      const saved = await trade.saveDraft(body(), draft || undefined); setDraft(saved.id);
      await removeLocalDraft(session).catch(() => undefined);
      if (publish) {
        const rfq = await trade.publish(saved.id);
        router.replace({ pathname: "/record/[kind]/[id]", params: { kind: "rfq", id: rfq.id } });
      } else setNotice("Draft saved.");
    } catch (e) { setError(errorText(e)); } finally { lock.current = false; setBusy(false); }
  }
  function saveOnDevice() {
    void saveLocalDraft(session, form).then(() => setNotice("Selected fields saved securely on this device. Specifications are excluded."))
      .catch(e => setError(errorText(e)));
  }
  function restoreOnDevice() {
    void loadLocalDraft(session).then(data => {
      if (data) { setForm(p => ({ ...p, ...data })); setNotice("Local draft restored."); }
      else setNotice("No local draft found.");
    }).catch(e => setError(errorText(e)));
  }
  return <><Label muted>Step {step} of 2</Label><Card>
    {step === 1 ? <><Heading>Requirements</Heading>
      {([["title", "RFQ title"], ["category_slug", "Category slug (e.g. rice)"], ["hs_code", "HS code (optional)"],
        ["quantity", "Quantity"], ["unit", "Unit (e.g. mt)"], ["destination_country", "Destination country"],
        ["origin_country_preference", "Preferred origin (optional)"], ["incoterm", "Trade term"], ["delivery_date", "Delivery date YYYY-MM-DD (optional)"],
        ["description", "Specifications and requirements"]] as [keyof typeof form, string][]).map(([k, label]) =>
        <Field key={k} label={label} value={form[k]} onChangeText={v => update(k, v)} keyboardType={k === "quantity" ? "decimal-pad" : "default"} multiline={k === "description"} />)}
      <Button label="Review requirements" onPress={() => { if (valid()) setStep(2); }} /></> :
      <><Heading>Review before publishing</Heading>{Object.entries(form).filter(([, v]) => v).map(([k, v]) =>
        <Label key={k}>{k.replace(/_/g, " ")} · {v}</Label>)}
        <Button secondary label="Edit requirements" onPress={() => setStep(1)} />
        <Button label="Publish RFQ" disabled={busy} onPress={() => confirmAction("Publish RFQ?", "Confirm the reviewed terms will be visible to suppliers.", () => void save(true))} /></>}
    <State error={error} />{notice ? <Label>{notice}</Label> : null}
    <Button secondary label={busy ? "Saving…" : "Save draft"} disabled={busy} onPress={() => void save(false)} />
    {!params.draft && <><Button secondary label="Save selected fields on device" onPress={saveOnDevice} />
      <Button secondary label="Restore local draft" onPress={restoreOnDevice} /></>}
  </Card></>;
}
export function RfqEditor() { return <Screen title="Prepare RFQ"><Gate><Editor /></Gate></Screen>; }
