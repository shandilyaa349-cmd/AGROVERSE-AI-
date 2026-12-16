"use client";

import { Suspense } from "react";
import { TradeFinder } from "@/components/finder/TradeFinder";
import { LoadingSkeleton } from "@/components/StateFeedback";

export default function SuppliersPage() {
  return <Suspense fallback={<LoadingSkeleton rows={3} />}><TradeFinder kind="supplier" /></Suspense>;
}
