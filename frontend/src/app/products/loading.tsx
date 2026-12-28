import { ListingGridSkeleton } from "@/components/StateFeedback";

export default function ProductsLoading() {
  return (
    <div className="mx-auto max-w-[1440px] px-4 py-8 sm:px-8" aria-busy="true" aria-label="Loading products">
      <div className="mb-6 h-8 w-56 animate-pulse rounded-lg bg-line/60" />
      <ListingGridSkeleton />
    </div>
  );
}
