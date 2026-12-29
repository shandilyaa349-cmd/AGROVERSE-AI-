"use client";

import Link from "next/link";
import { useAuth } from "@/lib/auth";
import { LoadingSkeleton } from "@/components/StateFeedback";

export function SignInNotice({
  icon,
  title,
  description,
  loginHref = "/auth/login",
  loginLabel = "Sign In",
  secondaryHref,
  secondaryLabel,
  className = "mx-auto max-w-3xl px-4 py-12",
}: {
  icon?: React.ReactNode;
  title: string;
  description: string;
  loginHref?: string;
  loginLabel?: string;
  secondaryHref?: string;
  secondaryLabel?: string;
  className?: string;
}) {
  return (
    <div className={className}>
      <section className="panel p-6 text-start sm:p-8">
        {icon ? <div className="mb-3 flex items-center">{icon}</div> : null}
        <h1 className="text-2xl font-bold text-ink [overflow-wrap:anywhere]">{title}</h1>
        <p className="mt-2 max-w-[65ch] text-sm leading-relaxed text-muted">{description}</p>
        {loginHref ? (
          <div className="mt-5 flex flex-wrap items-center gap-3">
            <Link href={loginHref} className="btn-primary inline-flex min-h-[44px] sm:min-h-[36px] items-center px-4 py-2 text-xs">
              {loginLabel}
            </Link>
            {secondaryHref && secondaryLabel ? (
              <Link href={secondaryHref} className="btn-secondary inline-flex min-h-[44px] sm:min-h-[36px] items-center px-4 py-2 text-xs">
                {secondaryLabel}
              </Link>
            ) : null}
          </div>
        ) : null}
      </section>
    </div>
  );
}

export function AccountGate({ children, returnTo }: { children: React.ReactNode; returnTo: string }) {
  const { loading, isAuthenticated } = useAuth();
  if (loading) return <LoadingSkeleton rows={3} />;
  if (!isAuthenticated) return <div className="account-page"><section className="account-card text-start"><h1>Sign in to continue</h1>
    <p>Your session may have expired. Sign in to access your workspace.</p>
    <Link className="btn-primary" href={`/auth/login?next=${encodeURIComponent(returnTo)}`}>Sign in</Link></section></div>;
  return children;
}
