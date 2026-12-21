import { AccountGate } from "@/components/AccountGate";
import { DeveloperPortal } from "@/components/DeveloperPortal";
import { privateRobots } from "@/lib/seo";

export const metadata = { title: "Developer portal | AGROVERSE AI", robots: privateRobots };

export default function Page() {
  return <AccountGate returnTo="/developers"><DeveloperPortal /></AccountGate>;
}
