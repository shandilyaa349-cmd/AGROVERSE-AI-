"use client";
import { useI18n } from "./LocaleProvider";

export function TranslationNotice() {
  const { locale, t } = useI18n();
  return locale === "en" ? null : <p lang={locale} className="mb-3 text-xs text-muted">{t("English fallback")}</p>;
}
