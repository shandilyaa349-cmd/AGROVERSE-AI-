import React, { useState } from "react";
import { View } from "react-native";
import { useRouter } from "expo-router";
import { Button, Card, Gate, Heading, Label, Screen, State, useResource } from "../components/ui";
import { trade } from "../lib/api";
function RfqList() {
  const router = useRouter(); const [publicList, setPublic] = useState(false); const [page, setPage] = useState(1);
  const result = useResource(() => publicList ? trade.publicRfqs(page) : trade.rfqs(page), [publicList, page]);
  const drafts = useResource(trade.drafts, []);
  return <><Button label="Prepare an RFQ" onPress={() => router.push("/rfq-editor")} />
    <View style={{ flexDirection: "row", gap: 8 }}><Button label="My RFQs" secondary={publicList} onPress={() => { setPublic(false); setPage(1); }} />
      <Button label="Public RFQs" secondary={!publicList} onPress={() => { setPublic(true); setPage(1); }} /></View>
    <State loading={result.loading} error={result.error} retry={result.retry} empty={result.data?.items.length === 0 ? "No RFQs to show." : undefined} />
    {result.data && <Label muted>{result.data.total} RFQs · Page {page}</Label>}
    {result.data?.items.map(r => <Card key={r.id}><Heading>{r.title}</Heading><Label>{r.quantity} {r.unit} · {r.destination_country}</Label>
      <Label muted>{r.status}{r.is_demo ? " · Demo" : ""}</Label>
      <Button secondary label="View RFQ" onPress={() => router.push({ pathname: "/record/[kind]/[id]", params: { kind: publicList ? "public-rfq" : "rfq", id: r.id } })} /></Card>)}
    <View style={{ flexDirection: "row", gap: 8 }}><Button secondary label="Previous" disabled={page === 1} onPress={() => setPage(p => p - 1)} />
      <Button secondary label="Next" disabled={!result.data || page * 20 >= result.data.total} onPress={() => setPage(p => p + 1)} /></View>
    <Heading>Saved drafts</Heading><State loading={drafts.loading} error={drafts.error} retry={drafts.retry} empty={drafts.data?.filter(d => !d.published_rfq_id).length === 0 ? "No saved drafts." : undefined} />
    {drafts.data?.filter(d => !d.published_rfq_id).map(d => <Button key={d.id} secondary label={String(d.data.title || "Untitled draft")} onPress={() => router.push({ pathname: "/rfq-editor", params: { draft: d.id } })} />)}
  </>;
}
export function RfqScreen() { return <Screen title="RFQs" subtitle="Manage requests and review sourcing opportunities."><Gate><RfqList /></Gate></Screen>; }
