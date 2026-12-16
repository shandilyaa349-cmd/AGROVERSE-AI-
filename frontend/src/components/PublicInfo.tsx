import type { ReactNode } from "react";
import Link from "next/link";
import { BrandMark } from "@/components/BrandMark";

export function PublicInfo({ title, intro, children }: { title: string; intro: string; children: ReactNode }) {
  return <div className="mx-auto max-w-4xl px-4 py-10 sm:px-8 sm:py-16">
    <header className="mb-8 rounded-2xl border border-line bg-paper px-5 py-7 sm:px-9 sm:py-10">
      <p className="mb-4 flex items-center gap-2 text-sm font-semibold text-brand"><BrandMark size={26} /> AGROVERSE AI resources</p>
      <h1 className="text-3xl font-semibold tracking-tight text-ink sm:text-5xl">{title}</h1>
      <p className="mt-4 max-w-2xl text-base leading-7 text-muted">{intro}</p>
    </header>
    <div className="space-y-5 [&>section]:rounded-xl [&>section]:border [&>section]:border-line [&>section]:bg-paper [&>section]:p-5 [&_h2]:mb-2 [&_h2]:text-xl [&_h2]:font-semibold [&_h2]:text-ink [&_p]:leading-7 [&_p]:text-muted [&_a]:font-semibold [&_a]:text-brand [&_a]:underline">
      {children}
    </div>
    <nav aria-label="Resource navigation" className="mt-8 flex flex-wrap gap-4 text-sm font-semibold text-brand">
      <Link href="/about">About</Link><Link href="/faq">FAQ</Link><Link href="/help">Help center</Link>
      <Link href="/contact">Contact</Link><Link href="/privacy-policy">Privacy information</Link><Link href="/features">Product features</Link>
    </nav>
  </div>;
}
