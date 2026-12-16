import { AccountGate } from "@/components/AccountGate";
import { SourcingWorkspace } from "@/components/SourcingWorkspace";

export default function SourcingPage() {
  return <AccountGate returnTo="/sourcing"><SourcingWorkspace /></AccountGate>;
}
