import Link from "next/link";
import { publicMetadata } from "@/lib/seo";
import { PublicInfo } from "@/components/PublicInfo";
export const metadata = publicMetadata("/privacy-policy", "Privacy Information | AGROVERSE AI", "Understand account data controls, private workspace information and support requests.");
export default function Page() {
  return <PublicInfo title="Privacy Information" intro="A summary of the privacy controls available in the workspace.">
    <section><h2>Account and workspace data</h2><p>Signed-in users can review privacy controls and request an account export or deletion. Some trade and audit records may require retention.</p><Link href="/privacy">Open account privacy controls</Link> · <Link href="/account-deletion">Account deletion instructions</Link></section>
    <section><h2>Private information</h2><p>Workspace messages, verification documents and research are subject to access controls. Avoid including passwords or sensitive documents in support requests.</p></section>
    <section><h2>Analytics preferences</h2><p>Optional analytics use the consent setting in your account privacy controls. You can change your preference there.</p></section>
    <section><h2>Need more help?</h2><Link href="/help">Browse help guides</Link> · <Link href="/contact">Contact support</Link></section>
  </PublicInfo>;
}
