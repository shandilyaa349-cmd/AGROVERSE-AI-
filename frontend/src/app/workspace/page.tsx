import { AccountGate } from "@/components/AccountGate";
import { EnterpriseWorkspace } from "@/components/EnterpriseWorkspace";
import { privateRobots } from "@/lib/seo";

export const metadata = { title: "Enterprise workspace | AGROVERSE AI", robots: privateRobots };
export default function Page() {
  return <AccountGate returnTo="/workspace"><EnterpriseWorkspace /></AccountGate>;
}
