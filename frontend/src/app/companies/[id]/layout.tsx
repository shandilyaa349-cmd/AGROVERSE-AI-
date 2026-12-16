import type { ReactNode } from "react";
import { listingMetadata } from "@/lib/seo";

export async function generateMetadata({ params }: { params: Promise<{ id: string }> }) {
  return listingMetadata("companies", (await params).id);
}

export default function Layout({ children }: { children: ReactNode }) { return children; }
