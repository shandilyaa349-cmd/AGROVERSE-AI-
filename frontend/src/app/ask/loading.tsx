export default function AskLoading() {
  return (
    <div className="mx-auto flex max-w-[1200px] flex-col gap-4 px-4 py-8 sm:px-8" aria-busy="true" aria-label="Loading ASK workspace">
      <div className="h-8 w-44 animate-pulse rounded-lg bg-line/60" />
      <div className="h-48 w-full animate-pulse rounded-2xl bg-line/40" />
      <div className="h-24 w-full animate-pulse rounded-2xl bg-line/40" />
    </div>
  );
}
