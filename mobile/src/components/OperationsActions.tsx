import React, { useRef, useState } from "react";
import { useRouter } from "expo-router";
import { Button, Card, Field, Heading, State, confirmAction, errorText } from "./ui";
import { api } from "../lib/session";
import { idPath } from "../lib/core";
export function CreateOrder({ quoteId }: { quoteId: string }) {
  const router = useRouter(); const lock = useRef(false); const [error, setError] = useState("");
  function create() {
    confirmAction("Create agreed order?", "This records the accepted terms. No payment or freight booking is initiated.", () => {
      if (lock.current) return; lock.current = true;
      void api<{ id: string }>("/api/v1/orders", { method: "POST", body: { quote_id: idPath(quoteId) } })
        .then(o => router.push({ pathname: "/record/[kind]/[id]", params: { kind: "order", id: o.id } }))
        .catch(e => setError(errorText(e))).finally(() => { lock.current = false; });
    });
  }
  return <><Button label="Create agreed order" onPress={create} /><State error={error} /></>;
}
export function CreateShipment({ orderId, onComplete }: { orderId: string; onComplete: () => void }) {
  const [open, setOpen] = useState(false); const [quantity, setQuantity] = useState("");
  const [origin, setOrigin] = useState(""); const [destination, setDestination] = useState("");
  const [mode, setMode] = useState("sea"); const [depart, setDepart] = useState(""); const [arrive, setArrive] = useState("");
  const [error, setError] = useState(""); const lock = useRef(false);
  function save() {
    if (lock.current) return;
    if (!(Number(quantity) > 0) || !/^[A-Z]{2}$/.test(origin) || !/^[A-Z]{2}$/.test(destination)) {
      setError("Enter a positive quantity and two-letter country codes."); return;
    }
    confirmAction("Record shipment?", "This creates a manual record linked to the order.", () => {
      if (lock.current) return; lock.current = true; setError("");
      void api("/api/v1/trade-operations/shipments", { method: "POST", body: { order_id: idPath(orderId), quantity,
        origin, destination, transport_mode: mode, ...(depart ? { estimated_departure: depart } : {}),
        ...(arrive ? { estimated_arrival: arrive } : {}) } })
        .then(() => { setOpen(false); onComplete(); }).catch(e => setError(errorText(e))).finally(() => { lock.current = false; });
    });
  }
  return open ? <Card><Heading>Manual shipment record</Heading><Field label="Quantity in order units" value={quantity} onChangeText={setQuantity} keyboardType="decimal-pad" />
    <Field label="Origin code" value={origin} onChangeText={v => setOrigin(v.toUpperCase().slice(0, 2))} />
    <Field label="Destination code" value={destination} onChangeText={v => setDestination(v.toUpperCase().slice(0, 2))} />
    <Field label="Transport (sea, air, road, rail, multimodal, other)" value={mode} onChangeText={setMode} />
    <Field label="Estimated departure YYYY-MM-DD" value={depart} onChangeText={setDepart} />
    <Field label="Estimated arrival YYYY-MM-DD" value={arrive} onChangeText={setArrive} />
    <State error={error} /><Button label="Record shipment" onPress={save} /><Button secondary label="Cancel" onPress={() => setOpen(false)} /></Card> :
    <Button secondary label="Add shipment record" onPress={() => setOpen(true)} />;
}
export function UpdateMilestone({ id, onComplete }: { id: string; onComplete: () => void }) {
  const [status, setStatus] = useState("documents_prepared"); const [note, setNote] = useState(""); const [error, setError] = useState(""); const lock = useRef(false);
  function save() {
    confirmAction("Record milestone?", "The server will validate the transition and notify authorized workspace users in-app.", () => {
      if (lock.current) return; lock.current = true;
      void api("/api/v1/trade-operations/shipments/" + idPath(id) + "/events", { method: "POST", body: { status, note: note || null } })
        .then(onComplete).catch(e => setError(errorText(e))).finally(() => { lock.current = false; });
    });
  }
  return <Card><Heading>Record manual milestone</Heading>
    {["documents_prepared", "dispatched", "in_transit", "arrived", "delivered", "cancelled"].map(s =>
      <Button key={s} secondary={s !== status} label={s.replace(/_/g, " ")} onPress={() => setStatus(s)} />)}
    <Field label="Note (optional)" value={note} onChangeText={setNote} maxLength={1000} />
    <State error={error} /><Button label="Review milestone" onPress={save} /></Card>;
}
