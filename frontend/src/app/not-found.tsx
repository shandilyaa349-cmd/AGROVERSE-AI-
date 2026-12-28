import Link from "next/link";

export default function NotFound() {
  return (
    <section className="mx-auto flex min-h-[60vh] max-w-2xl flex-col items-center justify-center px-4 py-16 text-center">
      <p className="text-xs font-semibold uppercase tracking-widest text-brand">404 · Not found</p>
      <h1 className="mt-2 text-3xl font-semibold text-ink">We couldn&apos;t find that page</h1>
      <p className="mt-2 text-sm text-muted">
        The listing, company, or workspace link may have moved or been removed.
      </p>
      <div className="mt-8 flex flex-wrap justify-center gap-3">
        <Link href="/products" className="btn-primary">
          Browse products
        </Link>
        <Link href="/suppliers" className="btn-secondary">
          Find suppliers
        </Link>
        <Link href="/rfqs" className="btn-secondary">
          RFQs
        </Link>
        <Link href="/ask" className="btn-secondary">
          ASK AI
        </Link>
      </div>
    </section>
  );
}
