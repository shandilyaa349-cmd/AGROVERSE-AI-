import React, { useRef, useState } from "react";
import { useLocalSearchParams, useRouter } from "expo-router";
import { Button, Card, Field, Gate, Heading, Label, Screen, State, confirmAction, errorText, useResource } from "../components/ui";
import { Upload } from "../components/Upload";
import { CreateOrder, CreateShipment, UpdateMilestone } from "../components/OperationsActions";
import { api } from "../lib/session";
import { trade } from "../lib/api";
import { formatMoney, idPath } from "../lib/core";
import { useApp } from "../state/AppState";
import type { Quote, RecordData } from "../lib/types";
const paths: Record<string, string> = { company: "/api/v1/companies/", rfq: "/api/v1/rfqs/", "public-rfq": "/api/v1/rfqs/public/",
  order: "/api/v1/orders/", shipment: "/api/v1/trade-operations/shipments/" };
const fields: Record<string, string[]> = {
  company: ["display_name", "name", "company_type", "country", "description", "verification_status"],
  rfq: ["title", "category_slug", "hs_code", "quantity", "unit", "destination_country", "origin_country_preference", "incoterm", "delivery_date", "description", "status", "is_demo"],
  order: ["id", "rfq_id", "quote_id", "quantity", "unit", "status", "incoterm", "created_at"],
  shipment: ["commodity", "quantity", "unit", "origin", "destination", "origin_country", "destination_country", "transport_mode", "carrier", "estimated_departure", "estimated_arrival", "status", "reference"]
};
function QuoteForm({ id, unit }: { id: string; unit: string }) {
  const [price, setPrice] = useState(""); const [quantity, setQuantity] = useState(""); const [currency, setCurrency] = useState("USD");
  const [moq, setMoq] = useState(""); const [term, setTerm] = useState("");
  const [days, setDays] = useState("14"); const [error, setError] = useState(""); const [done, setDone] = useState(false); const lock = useRef(false);
  function submit() {
    if (lock.current) return;
    if (!(Number(price) > 0 && Number(quantity) > 0 && Number(moq) > 0 && term.trim().length >= 2 &&
      Number(days) >= 1 && Number(days) <= 365 && ["USD","INR","AED","EUR","GBP"].includes(currency))) {
      setError("Enter a valid price, quantity, minimum order, trade term, currency and delivery days."); return;
    }
    confirmAction("Submit quotation?", "The buyer will receive this quotation for review.", () => {
      if (lock.current) return; lock.current = true; setError("");
      void api("/api/v1/rfqs/" + idPath(id) + "/quotes", { method: "POST", body: { unit_price: price, currency,
        quantity_offered: quantity, unit, moq_offered: moq, lead_time_days: Number(days), incoterm: term.trim().toUpperCase() } })
        .then(() => setDone(true)).catch(e => setError(errorText(e))).finally(() => { lock.current = false; });
    });
  }
  return <Card><Heading>Submit quotation</Heading><Field label="Unit price" value={price} onChangeText={setPrice} keyboardType="decimal-pad" />
    <Field label="Currency (USD, INR, AED, EUR, GBP)" value={currency} onChangeText={v => setCurrency(v.toUpperCase())} />
    <Field label={"Quantity (" + unit + ")"} value={quantity} onChangeText={setQuantity} keyboardType="decimal-pad" />
    <Field label={"Minimum order (" + unit + ")"} value={moq} onChangeText={setMoq} keyboardType="decimal-pad" />
    <Field label="Trade term" value={term} onChangeText={setTerm} autoCapitalize="characters" />
    <Field label="Lead time in days" value={days} onChangeText={setDays} keyboardType="number-pad" />
    <State error={error} />{done ? <Label>Quotation submitted.</Label> : <Button label="Review and submit" onPress={submit} />}</Card>;
}
function Quotes({ id }: { id: string }) {
  const data = useResource(() => trade.quotes(id), [id]); const { locale } = useApp(); const [error, setError] = useState("");
  const lock = useRef(false);
  return <Card><Heading>Quotations</Heading><State loading={data.loading} error={data.error} retry={data.retry} empty={data.data?.length === 0 ? "No quotations yet." : undefined} />
    <State error={error} />{data.data?.map((q: Quote) => <Card key={q.id}><Label>{q.supplier_company_name || "Supplier quotation"} · {q.status}</Label>
      <Label>{formatMoney(q.unit_price, q.currency, locale)} · {q.quantity_offered} {q.unit || ""}</Label>
      <Label muted>Delivery · {q.lead_time_days ? q.lead_time_days + " days" : "Not recorded"}</Label>
      <Label muted>Trade term · {q.incoterm || "Not recorded"}</Label>
      <Label muted>Valid until · {q.valid_until || "Not recorded"}</Label>
      <Label muted>Specifications · {q.specifications || "Not recorded"}</Label>
      {q.status === "accepted" && <CreateOrder quoteId={q.id} />}
      {["submitted", "under_review"].includes(q.status) && <Button label="Accept quotation" onPress={() => confirmAction("Accept quotation?", "This awards the RFQ. Create the agreed order after acceptance.", () => {
        if (lock.current) return; lock.current = true;
        void trade.accept(q.id).then(data.retry).catch(e => setError(errorText(e))).finally(() => { lock.current = false; });
      })} />}</Card>)}</Card>;
}
function Details({ kind, id }: { kind: string; id: string }) {
  const router = useRouter(); const { session } = useApp(); const [notice, setNotice] = useState(""); const [error, setError] = useState(""); const lock = useRef(false);
  const path = paths[kind];
  const data = useResource(() => {
    if (!path) return Promise.reject(new Error("Unknown record type."));
    return kind === "company" ? trade.company(id) : api<RecordData>(path + idPath(id));
  }, [path, id]);
  const row = data.data;
  function save() {
    if (!session) { router.push("/auth"); return; }
    if (lock.current) return; lock.current = true;
    void trade.saveCompany(id).then(() => setNotice("Supplier saved to shortlist.")).catch(e => setError(errorText(e))).finally(() => { lock.current = false; });
  }
  return <><State loading={data.loading} error={data.error} retry={data.retry} />
    {row && <Card><Heading>{String(row.title || row.display_name || row.commodity || kind)}</Heading>
      {((fields[kind === "public-rfq" ? "rfq" : kind] || [])).filter(k => row[k] != null && typeof row[k] !== "object")
        .map(k => <Label key={k} muted>{k.replace(/_/g, " ")} · {String(row[k])}</Label>)}
      {kind === "company" && <Button label="Save supplier" onPress={save} />}
      {kind === "company" && <Button secondary label="Prepare RFQ" onPress={() => router.push("/rfq-editor")} />}
      <State error={error} />{notice ? <Label>{notice}</Label> : null}</Card>}
    {row && kind === "rfq" && <Quotes id={id} />}
    {row && kind === "public-rfq" && <QuoteForm id={id} unit={String(row.unit || "mt")} />}
    {row && kind === "order" && <><CreateShipment orderId={id} onComplete={data.retry} />
      <Button secondary label="View shipments" onPress={() => router.push({ pathname: "/workspace/[section]", params: { section: "shipments" } })} /></>}
    {row && kind === "shipment" && <><Card><Heading>Manual timeline</Heading>
      {Array.isArray(row.events) && row.events.length ? (row.events as RecordData[]).map((e, i) =>
        <Label key={i}>{String(e.status || e.kind || "Event")} · {String(e.occurred_at || e.created_at || "Date not recorded")}</Label>) : <Label muted>No recorded events.</Label>}</Card>
      <UpdateMilestone id={id} onComplete={data.retry} />
      <Card><Heading>Documents</Heading>{Array.isArray(row.documents) && (row.documents as RecordData[]).map((d, i) =>
        <Label key={i}>{String(d.kind || "Document")} · {String(d.status || "Recorded")}</Label>)}
        <Label muted>New uploads remain private to your organization.</Label><Upload shipmentId={id} onComplete={data.retry} /></Card>
      {Array.isArray(row.issues) && row.issues.length > 0 && <Card><Heading>Exceptions</Heading>{(row.issues as RecordData[]).map((x, i) =>
        <Label key={i}>{String(x.description || x.kind || "Issue")} · {String(x.status || "")}</Label>)}</Card>}</>}
  </>;
}
export function DetailScreen() {
  const { kind, id, chunk } = useLocalSearchParams<{ kind: string; id: string; chunk?: string }>();
  return <Screen title="Record details">{kind === "company" ? <Details kind={kind} id={id} /> :
    <Gate>{kind === "document" ? <DocumentPreview id={id} chunk={chunk} /> : <Details kind={kind} id={id} />}</Gate>}</Screen>;
}
function DocumentPreview({ id, chunk }: { id: string; chunk?: string }) {
  const data = useResource(() => api<{ document: { original_filename: string }; chunks: { id: string; content: string; page_number?: number }[] }>(
    "/api/ask/documents/" + idPath(id) + "/chunks" + (chunk && /^\d+$/.test(chunk) ? "?chunk_index=" + chunk : "")
  ), [id, chunk]);
  return <><State loading={data.loading} error={data.error} retry={data.retry} />
    {data.data && <Heading>{data.data.document.original_filename}</Heading>}
    {data.data?.chunks.map(c => <Card key={c.id}><Label muted>{c.page_number ? "Page " + c.page_number : "Extracted passage"}</Label><Label>{c.content}</Label></Card>)}</>;
}
