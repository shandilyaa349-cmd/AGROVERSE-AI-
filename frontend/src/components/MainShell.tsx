"use client";

import React from "react";
import { usePathname } from "next/navigation";
import { useAuth } from "@/lib/auth";
import { WorkspaceSidebar } from "@/components/WorkspaceSidebar";
import { ContextHelp } from "@/components/ContextHelp";

export function MainShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const isAsk = pathname === "/ask" || pathname.startsWith("/ask/");
  const { isAuthenticated } = useAuth();
  const workspace = isAuthenticated && !isAsk && /^\/(dashboard|business-intelligence|ai-workspace|research-reports|document-intelligence|settings|onboarding|products|suppliers|buyers|categories|rfqs|orders|shortlist|sourcing|approvals|trade-intelligence|trade-operations|inquiries|notifications|verification)(\/|$)/.test(pathname);

  if (workspace) return <div className="workspace-layout"><WorkspaceSidebar />
    <main id="main-content" data-surface="marketplace" className="workspace-main">{children}<ContextHelp /></main></div>;

  return (
    <main
      id="main-content"
      data-surface={isAsk ? "ask-light" : "marketplace"}
      className="flex-1"
    >
      {children}
      <ContextHelp />
    </main>
  );
}
