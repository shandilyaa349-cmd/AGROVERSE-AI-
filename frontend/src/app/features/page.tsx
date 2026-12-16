import { MarketingPage } from "@/components/MarketingPage";
import { marketingContent } from "@/lib/marketing-content";
import { publicMetadata } from "@/lib/seo";

export const metadata = publicMetadata("/features", "Product Features | AGROVERSE AI",
  "Explore agricultural sourcing, cited ASK research, supplier comparison and RFQ workflows.");

export default function Page() {
  return <MarketingPage content={marketingContent.features} />;
}
