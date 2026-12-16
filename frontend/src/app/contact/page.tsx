import { publicMetadata } from "@/lib/seo";
import { SupportDesk } from "@/components/SupportDesk";
export const metadata = publicMetadata("/contact", "Contact Support | AGROVERSE AI", "Find help or submit a private support request from your AGROVERSE AI account.");
export default function Page() { return <SupportDesk />; }
