"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { CircleHelp } from "lucide-react";

const guides: [string, string, string][] = [
  ["/rfqs", "create-rfq", "RFQ guide"], ["/orders", "order-milestones", "Order milestones guide"],
  ["/verification", "verification", "Verification guide"], ["/ask", "ask-research", "ASK research guide"],
  ["/products", "buyer-search", "Supplier search guide"], ["/suppliers", "buyer-search", "Supplier search guide"],
  ["/onboarding", "getting-started", "Getting started guide"], ["/settings", "account-privacy", "Privacy guide"],
];
export function ContextHelp() {
  const path = usePathname();
  const guide = guides.find(([prefix]) => path === prefix || path.startsWith(prefix + "/"));
  if (!guide) return null;
  return <aside className="context-help"><Link href={"/help/" + guide[1]}><CircleHelp size={16} aria-hidden="true" /> {guide[2]}</Link></aside>;
}
