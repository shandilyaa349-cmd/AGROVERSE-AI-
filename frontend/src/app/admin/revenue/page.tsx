import { AccountGate } from "@/components/AccountGate";
import { RevenueWorkspace } from "@/components/RevenueWorkspace";
import { privateRobots } from "@/lib/seo";

export const metadata = { title: "Revenue dashboard | AGROVERSE AI", robots: privateRobots };
export default function Page() {
  return <AccountGate returnTo="/admin/revenue"><RevenueWorkspace /></AccountGate>;
}
