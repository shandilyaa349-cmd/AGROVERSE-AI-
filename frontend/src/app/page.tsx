import HomePageContent from "@/components/HomePageContent";
import { indexingEnabled, publicMetadata, siteOrigin } from "@/lib/seo";

export const metadata = publicMetadata("/", "AGROVERSE AI — Agricultural Trade & B2B Sourcing",
  "Find agricultural suppliers, research trade markets and manage bulk sourcing requests in one workspace.");

export default function HomePage() {
  const structuredData = indexingEnabled()
    ? JSON.stringify({ "@context": "https://schema.org", "@type": "WebSite", name: "AGROVERSE AI", url: siteOrigin() })
    : null;
  return <>{structuredData && <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: structuredData.replace(/</g, "\\u003c") }} />}
    <HomePageContent /></>;
}
