import { notFound } from "next/navigation";
import { MarketingPage } from "@/components/MarketingPage";
import { marketingContent } from "@/lib/marketing-content";
import { publicMetadata } from "@/lib/seo";

const audiences = ["buyers", "suppliers", "trade-intelligence"] as const;
type Params = { audience: string };

export const dynamicParams = false;
export function generateStaticParams() {
  return audiences.map(audience => ({ audience }));
}

function contentFor(audience: string) {
  if (!(audiences as readonly string[]).includes(audience)) notFound();
  return marketingContent[audience];
}

export async function generateMetadata({ params }: { params: Promise<Params> }) {
  const { audience } = await params;
  const content = contentFor(audience);
  return publicMetadata("/solutions/" + audience, content.eyebrow + " | AGROVERSE AI", content.intro);
}

export default async function Page({ params }: { params: Promise<Params> }) {
  const { audience } = await params;
  return <MarketingPage content={contentFor(audience)} />;
}
