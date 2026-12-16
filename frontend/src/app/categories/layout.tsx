import type { ReactNode } from "react";
import { publicMetadata } from "@/lib/seo";

export const metadata = publicMetadata("/categories", "Agricultural Categories | AGROVERSE AI", "Browse agricultural categories and commodity classifications.");

export default function Layout({ children }: { children: ReactNode }) {
  return children;
}
