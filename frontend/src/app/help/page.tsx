import { publicMetadata } from "@/lib/seo";
import { HelpCenter } from "@/components/HelpCenter";
export const metadata = publicMetadata("/help", "Help Center | AGROVERSE AI", "Find practical guides to agricultural sourcing, supplier onboarding and trade research.");
export default function Page() { return <HelpCenter />; }
