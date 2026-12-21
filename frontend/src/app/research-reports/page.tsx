import { Suspense } from "react";
import { AccountGate } from "@/components/AccountGate";
import { ReportsDashboard } from "@/components/reports/ReportsDashboard";
import { privateRobots } from "@/lib/seo";
import "./reports.css";

export const metadata = { title: "Research Reports | AGROVERSE AI", robots: privateRobots };
export default function Page() {
  return <AccountGate returnTo="/research-reports"><Suspense fallback={<p role="status">Loading reports…</p>}>
    <ReportsDashboard />
  </Suspense></AccountGate>;
}
