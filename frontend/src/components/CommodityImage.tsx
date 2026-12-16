import Image from "next/image";
import { Wheat } from "lucide-react";

// Illustrative images describe commodity families, never a supplier's actual stock.
const subjects = [
  { match: /mango.*pulp|pulp.*mango/i, key: "mango-pulp", category: "fruits", hs: ["080450", "200799", "200899"], src: "/mango-pulp-fresh.png" },
  { match: /turmeric.*powder|powder.*turmeric/i, key: "turmeric-powder", category: "spices", hs: ["091030"], processed: true },
  { match: /rice.*flour|flour.*rice/i, key: "rice-flour", category: "grains", hs: ["110290"], processed: true },
  { match: /\bgreen cardamom\b|\bsmall cardamom\b/i, key: "cardamom", category: "spices", hs: ["090831", "090832"] },
  { match: /\bblack pepper\b|\bpeppercorns?\b/i, key: "black-pepper", category: "spices", hs: ["090411"] },
  { match: /\b(dried? (red )?(chillies|chilis|chilies)|red chilli|red chili)\b/i, key: "chilli", category: "spices", hs: ["090421"] },
  { match: /\bcoriander\b/i, key: "coriander", category: "spices", hs: ["090921"] },
  { match: /\bmung\b|\bmoong\b|\bmungbean\b/i, key: "mung", category: "pulses", hs: ["071331"] },
  { match: /\burad\b|\bblack matpe\b/i, key: "urad", category: "pulses", hs: ["071331"] },
  { match: /\bpigeon peas?\b|\btoor dal\b|\barhar\b/i, key: "pigeon-pea", category: "pulses", hs: ["071360"] },
  { match: /\bturmeric\b/i, key: "turmeric", category: "spices", hs: ["091030"] },
  { match: /\bbasmati\b|\brice\b/i, key: "rice", category: "rice", hs: ["1006"] },
  { match: /\bchickpeas?\b|\bkabuli\b/i, key: "chickpea", category: "pulses", hs: ["071320"] },
  { match: /\bcumin\b/i, key: "cumin", category: "spices", hs: ["090931"] },
  { match: /\bsesame\b/i, key: "sesame", category: "oilseeds", hs: ["120740"] },
  { match: /\bmango(?:es|s)?\b/i, key: "mango", category: "fruits", hs: ["080450"] },
  { match: /\bcashews?\b/i, key: "cashew", category: "nuts", hs: ["0801"] },
  { match: /\bwheat\b/i, key: "wheat", category: "grains", hs: ["1001"] },
  { match: /\blentils?\b|\bmasoor\b/i, key: "lentil", category: "pulses", hs: ["071340"] },
  { match: /\bonions?\b/i, key: "onion", category: "vegetables", hs: ["0703"] },
  { match: /\bgarlic\b/i, key: "garlic", category: "vegetables", hs: ["0703"] },
  { match: /\bpotatoes?\b/i, key: "potato", category: "vegetables", hs: ["0701"] },
  { match: /\bmaize\b|\bcorn\b/i, key: "maize", category: "grains", hs: ["1005"] },
  { match: /\bsoybeans?\b|\bsoya beans?\b/i, key: "soybean", category: "oilseeds", hs: ["1201"] },
  { match: /\bcoffee\b/i, key: "coffee", category: "other_agricultural_produce", hs: ["0901"] },
  { match: /\btea\b/i, key: "tea", category: "other_agricultural_produce", hs: ["0902"] },
  { match: /\bginger\b/i, key: "ginger", category: "spices", hs: ["0910"] },
  { match: /\bgroundnuts?\b|\bpeanuts?\b/i, key: "groundnut", category: "oilseeds", hs: ["1202"] },
];

// A whole commodity photo cannot represent a processed product.
const processed = /\b(flour|powder|oil|paste|pulp|juice|extract|starch|syrup|meal|flakes|bran)\b/i;

export const categoryPhoto: Record<string, string> = {
  grains: "wheat", rice: "rice", pulses: "chickpea", spices: "turmeric",
  fruits: "mango", oilseeds: "sesame", nuts: "cashew",
  vegetables: "onion", seeds: "planting-seeds", other_agricultural_produce: "tea",
};

export const commodityThumbnail = (key: string) => `/thumbs/commodity-${key}.webp`;

export function CommodityImage({
  title, hsCode, categorySlug, detail = false,
}: {
  title: string;
  hsCode?: string;
  categorySlug?: string;
  detail?: boolean;
}) {
  const match = subjects.find((item) => item.match.test(title));
  const isPulp = match?.key === "mango-pulp";
  const subject = match &&
    (!processed.test(title) || isPulp || ("processed" in match && match.processed)) &&
    (!categorySlug || match.category === categorySlug) &&
    (!hsCode || match.hs.some((prefix) => hsCode.replace(/\D/g, "").startsWith(prefix)))
    ? match : undefined;
  const src = subject && ("src" in subject ? subject.src : `/commodity-${subject.key}.webp`);

  return (
    <figure className={detail ? "commodity-media commodity-media-detail" : "commodity-media"}>
      {src && subject ? (
        <Image
          src={detail ? src : commodityThumbnail(subject.key)}
          alt={`Illustrative photograph of ${subject.key.replace("-", " ")}`}
          width={detail && isPulp ? 1254 : detail ? 418 : 384}
          height={detail && isPulp ? 1254 : detail ? 418 : 384}
          sizes={detail ? "(max-width: 1023px) calc(100vw - 48px), (max-width: 1152px) 55vw, 600px" : undefined}
          unoptimized={!detail}
          className="commodity-generated-photo"
        />
      ) : (
        <div className="commodity-fallback">
          <Wheat size={32} aria-hidden="true" />
          <span>Product photo unavailable</span>
        </div>
      )}
      {detail && src && <figcaption>Illustrative image · Confirm the actual batch with the supplier</figcaption>}
    </figure>
  );
}
