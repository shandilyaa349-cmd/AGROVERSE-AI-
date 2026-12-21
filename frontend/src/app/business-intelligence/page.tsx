import { AccountGate } from "@/components/AccountGate";
import { BusinessIntelligence } from "@/components/BusinessIntelligence";
import { privateRobots } from "@/lib/seo";
import "./bi.css";

export const metadata = { title: "Business Intelligence | AGROVERSE AI", robots: privateRobots };
export default function Page() {
  return <AccountGate returnTo="/business-intelligence"><BusinessIntelligence /></AccountGate>;
}
