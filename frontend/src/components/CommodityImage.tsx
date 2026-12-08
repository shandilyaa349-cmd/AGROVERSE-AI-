import { Package } from "lucide-react";

const subjects = [
  { match: /turmeric/i, name: "Turmeric fingers", x: 0, y: 0 },
  { match: /basmati|\brice\b/i, name: "Basmati rice", x: 50, y: 0 },
  { match: /chickpea|kabuli/i, name: "Kabuli chickpeas", x: 100, y: 0 },
  { match: /cumin/i, name: "Cumin seeds", x: 0, y: 50 },
  { match: /sesame/i, name: "White sesame seeds", x: 50, y: 50 },
  { match: /mango/i, name: "Alphonso mangoes", x: 100, y: 50 },
  { match: /cashew/i, name: "Whole cashew kernels", x: 0, y: 100 },
  { match: /wheat/i, name: "Wheat grains", x: 50, y: 100 },
  { match: /lentil|masoor/i, name: "Red lentils", x: 100, y: 100 },
];

export function CommodityImage({ title, detail = false }: { title: string; detail?: boolean }) {
  const subject = subjects.find((item) => item.match.test(title));
  return (
    <figure className={detail ? "commodity-media commodity-media-detail" : "commodity-media"}>
      {subject ? (
        <div role="img" aria-label={`${subject.name} — illustrative commodity photograph`}
          className="commodity-photo"
          style={{ backgroundImage: "url('/commodity-catalog.png')", backgroundPosition: `${subject.x}% ${subject.y}%` }} />
      ) : (
        <div className="commodity-fallback"><Package size={32} aria-hidden="true" /><span>Product photo pending</span></div>
      )}
      {detail && subject && <figcaption>Illustrative commodity photograph · Request supplier photos before ordering</figcaption>}
    </figure>
  );
}
