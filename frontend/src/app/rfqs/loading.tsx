import { LoadingSkeleton } from "@/components/StateFeedback";

export default function RfqsLoading() {
  return (
    <div className="mx-auto max-w-[1200px] px-4 py-8 sm:px-8" aria-busy="true" aria-label="Loading RFQs">
      <div className="mb-6 h-8 w-52 animate-pulse rounded-lg bg-line/60" />
      <LoadingSkeleton rows={4} />
    </div>
  );
}
