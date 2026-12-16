import React, { useState } from "react";
import { View } from "react-native";
import { Image } from "expo-image";
import { useRouter } from "expo-router";
import { Button, Card, Field, Heading, Label, Screen, State, useResource } from "../components/ui";
import { trade } from "../lib/api";
import { commodityImage } from "../lib/imagery";
import { formatMoney } from "../lib/core";
import { useApp } from "../state/AppState";
function Listings() {
  const router = useRouter(); const { locale } = useApp();
  const [input, setInput] = useState(""); const [countryInput, setCountryInput] = useState("");
  const [categoryInput, setCategoryInput] = useState(""); const [filters, setFilters] = useState(false);
  const [hsInput, setHsInput] = useState(""); const [verificationInput, setVerificationInput] = useState("");
  const [query, setQuery] = useState({ q: "", country: "", category: "", hs: "", verification: "" }); const [page, setPage] = useState(1);
  const [companies, setCompanies] = useState(false);
  const result = useResource(() => companies ? Promise.resolve(null) : trade.products(query.q, query.country, query.category, page, query.hs, query.verification), [query, page, companies]);
  const sellers = useResource(() => companies ? trade.companies(query.q, query.country, query.category, page, query.verification) : Promise.resolve(null), [query, page, companies]);
  function search() { setPage(1); setQuery({ q: input.trim(), country: countryInput.trim(), category: categoryInput.trim(),
    hs: hsInput.trim(), verification: verificationInput.trim() }); }
  const active = companies ? sellers : result;
  return <><Field label="Commodity, product or company" value={input} onChangeText={setInput} onSubmitEditing={search} returnKeyType="search" />
    <View style={{ flexDirection: "row", gap: 8 }}><Button label="Products" secondary={companies} onPress={() => { setCompanies(false); setPage(1); }} />
      <Button label="Suppliers" secondary={!companies} onPress={() => { setCompanies(true); setPage(1); }} /></View>
    <Button label="Search" onPress={search} /><Button secondary label={filters ? "Hide filters" : "Show filters"} onPress={() => setFilters(!filters)} />
    {filters && <Card><Field label="Origin country code" value={countryInput} onChangeText={setCountryInput} autoCapitalize="characters" />
      <Field label="Category slug (e.g. rice)" value={categoryInput} onChangeText={setCategoryInput} autoCapitalize="none" />
      {!companies && <Field label="HS code" value={hsInput} onChangeText={setHsInput} keyboardType="number-pad" />}
      <Field label="Verification status" value={verificationInput} onChangeText={setVerificationInput} autoCapitalize="none" />
      <Button label="Apply filters" onPress={search} /></Card>}
    <State loading={active.loading} error={active.error} retry={active.retry} empty={!active.loading && !active.error && active.data?.items.length === 0 ? "No listings match your search." : undefined} />
    {companies && sellers.data && <Label muted>{sellers.data.total} suppliers · Page {page}</Label>}
    {companies && sellers.data?.items.map(s => <Card key={s.id}><Heading>{s.display_name}</Heading>
      <Label muted>{s.country} · {s.verification_status || "Verification not recorded"}</Label>
      <Button secondary label="View supplier" onPress={() => router.push({ pathname: "/record/[kind]/[id]", params: { kind: "company", id: s.id } })} /></Card>)}
    {result.data && <Label muted>{result.data.total} listings · Page {page}</Label>}
    {result.data?.items.map(p => {
      const image = commodityImage(p.title);
      return <Card key={p.id}>{image && <><Image source={image} contentFit="cover" style={{ width: "100%", height: 150, borderRadius: 10 }} /><Label muted>Illustrative commodity image</Label></>}
        <Heading>{p.title}</Heading><Label>{p.company_name || p.supplier_name || "Supplier not recorded"}</Label>
        <Label muted>Origin {p.origin_country || "unknown"} · MOQ {p.moq ?? "—"} {p.unit || ""}</Label>
        <Label muted>Company verification: {p.company_verification_status || "Not recorded"}{p.is_demo ? " · Demo" : ""}</Label>
        {p.price_min_usd != null && <Label>{formatMoney(p.price_min_usd, "USD", locale)} indicative</Label>}
        <Button secondary label="View supplier" onPress={() => router.push({ pathname: "/record/[kind]/[id]", params: { kind: "company", id: p.company_id } })} />
        <Button label="Prepare RFQ" onPress={() => router.push({ pathname: "/rfq-editor", params: { title: p.title, category: p.category_slug, hs: p.hs_code || "", origin: p.origin_country || "" } })} />
      </Card>;
    })}
    <View style={{ flexDirection: "row", gap: 8 }}><Button secondary label="Previous" disabled={page === 1} onPress={() => setPage(p => p - 1)} />
      <Button secondary label="Next" disabled={!active.data || page * 20 >= active.data.total} onPress={() => setPage(p => p + 1)} /></View>
  </>;
}
export function MarketplaceScreen() {
  const { offline } = useApp();
  return <Screen title="Marketplace" subtitle="Browse agricultural listings and supplier details.">
    {offline ? <><Card><Heading>Offline commodity reference</Heading><Label muted>Bundled illustrations are available offline. Listings, prices and supplier details require a connection.</Label></Card>
      {["Rice", "Wheat", "Turmeric", "Mango", "Chickpea", "Cardamom"].map(name => {
        const image = commodityImage(name);
        return <Card key={name}>{image && <Image source={image} contentFit="cover" style={{ width: "100%", height: 120, borderRadius: 10 }} />}
          <Heading>{name}</Heading><Label muted>Illustrative commodity image</Label></Card>;
      })}</> : <Listings />}
  </Screen>;
}
