import { AccountGate } from "@/components/AccountGate";
import { BillingWorkspace } from "@/components/BillingWorkspace";
import { privateRobots } from "@/lib/seo";

export const metadata = { title: "Billing settings | AGROVERSE AI", robots: privateRobots };
export default function Page() {
  return <AccountGate returnTo="/settings/billing"><BillingWorkspace /></AccountGate>;
}
