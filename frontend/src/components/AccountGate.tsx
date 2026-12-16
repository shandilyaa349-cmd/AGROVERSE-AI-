"use client";

import Link from "next/link";
import { useAuth } from "@/lib/auth";
import { LoadingSkeleton } from "@/components/StateFeedback";

export function AccountGate({ children, returnTo }: { children: React.ReactNode; returnTo: string }) {
  const { loading, isAuthenticated } = useAuth();
  if (loading) return <LoadingSkeleton rows={3} />;
  if (!isAuthenticated) return <div className="account-page"><section className="account-card"><h1>Sign in to continue</h1>
    <p>Your session may have expired. Sign in to access your workspace.</p>
    <Link className="btn-primary" href={`/auth/login?next=${encodeURIComponent(returnTo)}`}>Sign in</Link></section></div>;
  return children;
}
