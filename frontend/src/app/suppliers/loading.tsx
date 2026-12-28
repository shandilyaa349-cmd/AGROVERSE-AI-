import { ListingGridSkeleton } from "@/components/StateFeedback";

export default function SuppliersLoading() {
  return (
    <div className="mx-auto max-w-[1440px] px-4 py-8 sm:px-8" aria-busy="true" aria-label="Loading suppliers">
      <div className="mb-6 h-8 w-48 animate-pulse rounded-lg bg-line/60" />
      <ListingGridSkeleton />
    </div>
  );
}
