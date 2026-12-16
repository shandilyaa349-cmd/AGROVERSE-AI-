"use client";

import { Suspense } from "react";
import { TradeFinder } from "@/components/finder/TradeFinder";
import { LoadingSkeleton } from "@/components/StateFeedback";

export default function BuyersPage() {
  return <Suspense fallback={<LoadingSkeleton rows={3} />}><TradeFinder kind="buyer" /></Suspense>;
}
