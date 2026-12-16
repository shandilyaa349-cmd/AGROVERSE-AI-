import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { LanguageLandingActions } from "@/components/LanguageLandingActions";
import { isLocale, languageNames, locales, translate } from "@/lib/i18n";
import { indexingEnabled, privateRobots, siteOrigin } from "@/lib/seo";

export function generateStaticParams() { return locales.map(locale => ({ locale })); }
type Props = { params: Promise<{ locale: string }> };
export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { locale } = await params;
  if (!isLocale(locale)) return { robots: privateRobots };
  const origin = siteOrigin();
  const title = translate(locale, "Agricultural trade intelligence, connected to sourcing.");
  const description = translate(locale, "Research trade markets, discover agricultural suppliers and coordinate bulk quotations in one workspace.");
  const languages = origin ? Object.fromEntries([
    ...locales.map(l => [l, new URL(`/language/${l}`, origin).toString()]),
    ["x-default", new URL("/language/en", origin).toString()],
  ]) : undefined;
  return { title: `${title} | AGROVERSE AI`, description,
    robots: indexingEnabled() ? { index: true, follow: true } : privateRobots,
    ...(origin ? { alternates: { canonical: new URL(`/language/${locale}`, origin).toString(), languages } } : {}),
    openGraph: { title, description, type: "website", locale, alternateLocale: locales.filter(l => l !== locale) },
  };
}
export default async function LanguagePage({ params }: Props) {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();
  return <section lang={locale} dir={locale === "ar" ? "rtl" : "ltr"} className="mx-auto max-w-3xl px-5 py-16">
    <p className="text-sm text-brand">AGROVERSE AI · {languageNames[locale]}</p>
    <h1 className="mt-4 text-4xl font-semibold text-ink">{translate(locale, "Agricultural trade intelligence, connected to sourcing.")}</h1>
    <p className="mt-4 text-lg text-muted">{translate(locale, "Research trade markets, discover agricultural suppliers and coordinate bulk quotations in one workspace.")}</p>
    <LanguageLandingActions locale={locale} />
  </section>;
}
