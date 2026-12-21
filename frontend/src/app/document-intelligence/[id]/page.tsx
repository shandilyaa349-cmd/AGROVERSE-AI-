import { AccountGate } from "@/components/AccountGate";
import { DocumentReview } from "@/components/documents/DocumentReview";
import { privateRobots } from "@/lib/seo";
import "../documents.css";

export const metadata = { title: "Document review | AGROVERSE AI", robots: privateRobots };
export default async function Page({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <AccountGate returnTo={`/document-intelligence/${id}`}><DocumentReview id={id} /></AccountGate>;
}
