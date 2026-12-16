import type { ReactNode } from "react";
import { publicMetadata } from "@/lib/seo";

export const metadata = publicMetadata("/buyers", "Agricultural Buyers | AGROVERSE AI", "Explore public agricultural buyer profiles and documented commodity interests.");

export default function Layout({ children }: { children: ReactNode }) {
  return children;
}
