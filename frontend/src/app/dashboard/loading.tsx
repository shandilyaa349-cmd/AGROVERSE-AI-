import { LoadingSkeleton } from "@/components/StateFeedback";

export default function DashboardLoading() {
  return (
    <div className="mx-auto max-w-[1280px] px-4 py-8 sm:px-8" aria-busy="true" aria-label="Loading dashboard">
      <div className="mb-6 h-9 w-60 animate-pulse rounded-lg bg-line/60" />
      <LoadingSkeleton rows={5} />
    </div>
  );
}
