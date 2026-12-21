import { AccountGate } from "@/components/AccountGate";
import { DocumentLibrary } from "@/components/documents/DocumentLibrary";
import { privateRobots } from "@/lib/seo";
import "./documents.css";

export const metadata = { title: "Document Intelligence | AGROVERSE AI", robots: privateRobots };
export default function Page() {
  return <AccountGate returnTo="/document-intelligence"><DocumentLibrary /></AccountGate>;
}
