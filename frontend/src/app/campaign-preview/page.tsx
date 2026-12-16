import Link from "next/link";
import { privateRobots } from "@/lib/seo";

export const metadata = {
  title: "Campaign Preview | AGROVERSE AI",
  robots: privateRobots,
};

export default function Page() {
  return (
    <article className="marketing-page">
      <header className="marketing-section-heading">
        <p className="marketing-kicker">Campaign draft · Internal review</p>
        <h1>Discover Agricultural Trade Opportunities with AGROVERSE AI</h1>
        <p>Explore an illustrative India–UAE basmati sourcing journey, from trade research to supplier comparison and RFQs.</p>
      </header>
      <div className="marketing-steps">
        {[
          ["Research the lane", "Review dated trade statistics and official references for the selected commodity."],
          ["Compare suppliers", "Review origin, minimum order and verification scope before saving a shortlist."],
          ["Prepare an RFQ", "Describe the quantity and destination, then review quotations with your team."],
        ].map(([title, body], i) => (
          <section className="marketing-step" key={title}>
            <span className="marketing-step-number">0{i + 1}</span><h2>{title}</h2><p>{body}</p>
          </section>
        ))}
      </div>
      <p className="marketing-lead">Synthetic example only. Live supplier availability and buyer intent require independent checks.</p>
      <Link className="btn-primary" href="/features">View product walkthrough</Link>
    </article>
  );
}
