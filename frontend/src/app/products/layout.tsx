import type { ReactNode } from "react";
import { publicMetadata } from "@/lib/seo";

export const metadata = publicMetadata("/products", "Agricultural Products | AGROVERSE AI", "Explore public agricultural product listings, origins and minimum order quantities.");

export default function Layout({ children }: { children: ReactNode }) {
  return children;
}
