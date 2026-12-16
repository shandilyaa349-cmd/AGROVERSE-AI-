import Link from "next/link";
import { publicMetadata } from "@/lib/seo";
import { PublicInfo } from "@/components/PublicInfo";
export const metadata = publicMetadata("/faq", "Frequently Asked Questions | AGROVERSE AI", "Answers about agricultural listings, verification, RFQs and ASK AI.");
export default function Page() {
  return <PublicInfo title="Frequently Asked Questions" intro="Practical answers for agricultural buyers and suppliers.">
      <section><h2>How does verification work?</h2><p>Authorized reviewers assess submitted evidence. A badge describes the scope of the review and does not guarantee stock, price or delivery.</p></section>
      <section><h2>How do I request a quotation?</h2><p>Sign in as a buyer, create an RFQ with quantity, destination and specifications, then review supplier quotations in your workspace.</p><Link href="/rfqs">Open RFQs</Link></section>
      <section><h2>What can ASK AI do?</h2><p>ASK helps organize agricultural research and document findings. Review citations and limitations before relying on a result.</p><Link href="/ask">Open ASK AI</Link></section>
      <section><h2>Are payments and shipping included?</h2><p>Payments, escrow and live freight booking are not enabled. Order and shipment milestones are recorded manually.</p></section>
    <section><h2>Need more help?</h2><Link href="/help">Browse help guides</Link> · <Link href="/contact">Contact support</Link></section>
  </PublicInfo>;
}
