import { AccountGate } from "@/components/AccountGate";
import { ReportEditor } from "@/components/reports/ReportEditor";
import { privateRobots } from "@/lib/seo";
import "../reports.css";

export const metadata = { title: "Report editor | AGROVERSE AI", robots: privateRobots };
export default async function Page({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <AccountGate returnTo={`/research-reports/${id}`}><ReportEditor id={id} /></AccountGate>;
}
