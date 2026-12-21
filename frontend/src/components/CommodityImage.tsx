import Image from "next/image";
import { Wheat } from "lucide-react";
import { matchCommodityImage } from "./commodity-image-match";
export { categoryPhoto } from "./commodity-image-match";

export const commodityThumbnail = (key: string) => `/thumbs/commodity-${key}.webp`;

export function CommodityImage({
  title, hsCode, categorySlug, detail = false,
}: {
  title: string;
  hsCode?: string;
  categorySlug?: string;
  detail?: boolean;
}) {
  const subject = matchCommodityImage(title, hsCode, categorySlug);
  const isPulp = subject?.key === "mango-pulp";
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
