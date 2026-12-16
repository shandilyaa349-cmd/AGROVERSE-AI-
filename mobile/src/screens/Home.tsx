import React from "react";
import { View } from "react-native";
import { Image } from "expo-image";
import { useRouter } from "expo-router";
import { Button, Card, Gate, Heading, Label, Screen, State, useResource } from "../components/ui";
import { trade } from "../lib/api";
import { useApp } from "../state/AppState";
function Dashboard() {
  const router = useRouter();
  const result = useResource(async () => {
    const values = await Promise.allSettled([trade.rfqs(), trade.myQuotes(), trade.orders(), trade.shipments(), trade.leads(), trade.conversations()]);
    return values;
  }, []);
  const labels = ["RFQs", "Quotations", "Orders", "Shipments", "Saved leads", "Research conversations"];
  const sections = ["rfqs", "quotations", "orders", "shipments", "shortlist", "ask"];
  return <><State loading={result.loading} error={result.error} retry={result.retry} />
    {result.data?.map((item, i) => {
      const value = item.status === "fulfilled" ? item.value : null;
      const count = value ? Array.isArray(value) ? value.length : value.total : null;
      return <Card key={labels[i]}><Heading>{labels[i]}</Heading><Label muted>{count === null ? "Unavailable · retry to refresh" : count + " records"}</Label>
        <Button secondary label={"View " + labels[i]} onPress={() => {
          const s = sections[i]; if (s === "rfqs") router.push("/rfqs"); else if (s === "ask") router.push("/ask");
          else if (s) router.push({ pathname: "/workspace/[section]", params: { section: s } });
        }} /></Card>;
    })}
    <Button secondary label="Refresh dashboard" onPress={result.retry} />
  </>;
}
export function HomeScreen() {
  const { session } = useApp(); const router = useRouter();
  return <Screen title="AGROVERSE AI" subtitle="Agricultural trade workspace">
    <Card><Image source={require("../../assets/hero-sourcing.webp")} contentFit="cover" contentPosition="right"
      accessibilityLabel="Illustrative rice and spices" style={{ width: "100%", height: 150, borderRadius: 12 }} />
      <Heading>Source with confidence</Heading><Label muted>Explore commodities, research trade lanes and manage your sourcing workflow.</Label>
      <View style={{ gap: 10 }}><Button label="Explore marketplace" onPress={() => router.push("/marketplace")} />
        <Button label="Open ASK AI" secondary onPress={() => router.push("/ask")} /></View>
    </Card>
    {session ? <Dashboard /> : <Gate><Dashboard /></Gate>}
  </Screen>;
}
