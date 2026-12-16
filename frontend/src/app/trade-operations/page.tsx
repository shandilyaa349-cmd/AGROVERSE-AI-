import { Suspense } from "react";
import { AccountGate } from "@/components/AccountGate";
import { TradeOperationsWorkspace } from "@/components/TradeOperationsWorkspace";

export default function TradeOperationsPage() {
  return <AccountGate returnTo="/trade-operations"><Suspense fallback={<p role="status">Loading trade operations…</p>}><TradeOperationsWorkspace /></Suspense></AccountGate>;
}
