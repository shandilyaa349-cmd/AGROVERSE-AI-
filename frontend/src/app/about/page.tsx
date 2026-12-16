import { publicMetadata } from "@/lib/seo";
import { MarketingPage } from "@/components/MarketingPage";
import { marketingContent } from "@/lib/marketing-content";
export const metadata = publicMetadata("/about", "About | AGROVERSE AI", "Learn how AGROVERSE AI helps agricultural buyers and suppliers work through sourcing and trade research.");
export default function Page() {
  return <MarketingPage content={marketingContent.about} />;
}
