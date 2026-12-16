import type { ReactNode } from "react";
import { publicMetadata } from "@/lib/seo";

export const metadata = publicMetadata("/suppliers", "Agricultural Suppliers | AGROVERSE AI", "Discover agricultural supplier profiles and review available verification evidence.");

export default function Layout({ children }: { children: ReactNode }) {
  return children;
}
