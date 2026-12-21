import { AccountGate } from "@/components/AccountGate";
import { AIWorkspace } from "@/components/AIWorkspace";
import { privateRobots } from "@/lib/seo";
import "./workspace.css";

export const metadata = { title: "AI Workspace | AGROVERSE AI", robots: privateRobots };

export default function Page() {
  return <AccountGate returnTo="/ai-workspace"><AIWorkspace /></AccountGate>;
}
