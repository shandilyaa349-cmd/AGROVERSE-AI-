"use client";

import Link from "next/link";
import { translate, type Locale } from "@/lib/i18n";
import { useI18n } from "./LocaleProvider";

export function LanguageLandingActions({ locale }: { locale: Locale }) {
  const { currency, time_zone, save } = useI18n();
  const choose = () => { void save({ locale, currency, time_zone }); };
  return <div className="mt-6 flex flex-wrap gap-3">
    <Link className="btn-primary" href="/products" onClick={choose}>{translate(locale, "Marketplace")}</Link>
    <Link className="btn-secondary" href="/ask" onClick={choose}>{translate(locale, "ASK AI")}</Link>
  </div>;
}
