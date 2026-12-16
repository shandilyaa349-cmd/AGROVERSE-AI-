import { PricingWorkspace } from "@/components/PricingWorkspace";
import { privateRobots } from "@/lib/seo";

export const metadata = {
  title: "Plan Preview | AGROVERSE AI",
  description: "Review draft AGROVERSE organization plans.",
  robots: privateRobots,
};

export default function Page() { return <PricingWorkspace />; }
