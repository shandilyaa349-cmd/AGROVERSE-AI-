import Image from "next/image";
import Link from "next/link";
import { ArrowRight, ArrowUpRight } from "lucide-react";
import { BrandMark } from "@/components/BrandMark";
import type { MarketingContent } from "@/lib/marketing-content";

const screens = [
  { name: "home", title: "Sourcing search", alt: "Local mobile homepage with ASK and marketplace search" },
  { name: "ask", title: "ASK AI", alt: "Local ASK workspace showing suggested questions and provider status" },
  { name: "marketplace", title: "Marketplace listing", alt: "Local marketplace listing for a synthetic basmati rice product" },
];

export function ProductWalkthrough() {
  return (
    <section className="marketing-walkthrough" aria-labelledby="walkthrough-title">
      <div className="marketing-section-heading">
        <p className="marketing-kicker">Product walkthrough</p>
        <h2 id="walkthrough-title">See the sourcing workspace</h2>
        <p>Local interface previews use synthetic data. Provider availability and live staging behavior require verification.</p>
      </div>
      <div className="marketing-screens">
        {screens.map((screen) => (
          <figure key={screen.name}>
            <div className="marketing-screen-image">
              <Image src={"/brand/screens/" + screen.name + ".webp"} width={700} height={1515}
                alt={screen.alt} sizes="(max-width: 700px) 80vw, 300px" unoptimized />
            </div>
            <figcaption>{screen.title}</figcaption>
          </figure>
        ))}
      </div>
    </section>
  );
}

export function MarketingPage({ content }: { content: MarketingContent }) {
  return (
    <article className="marketing-page">
      <header className="marketing-hero">
        <div className="marketing-hero-copy">
          <p className="marketing-kicker"><BrandMark size={25} />{content.eyebrow}</p>
          <h1>{content.title}</h1>
          <p className="marketing-lead">{content.intro}</p>
          <div className="marketing-actions">
            <Link className="btn-primary" href={content.action.href}>{content.action.label} <ArrowRight size={17} aria-hidden="true" /></Link>
            <Link className="btn-secondary" href="/auth/register">Join free</Link>
          </div>
        </div>
        <figure className="marketing-hero-image">
          <Image src={content.image} alt={content.imageAlt} width={900} height={700}
            sizes="(max-width: 800px) 100vw, 42vw" />
          <figcaption>Illustrative commodity imagery</figcaption>
        </figure>
      </header>
      <section className="marketing-details" aria-label="How it works">
        <div className="marketing-section-heading">
          <p className="marketing-kicker">How it works</p>
          <h2>Explore the workflow</h2>
        </div>
        <div className="marketing-steps">
          {content.sections.map((section, index) => (
            <div className="marketing-step" key={section.title}>
              <span className="marketing-step-number">0{index + 1}</span>
              <h3>{section.title}</h3><p>{section.body}</p>
            </div>
          ))}
        </div>
      </section>
      {content.showScreens && <ProductWalkthrough />}
      <section className="marketing-next">
        <div><p className="marketing-kicker">Next steps</p><h2>Explore AGROVERSE</h2></div>
        <div className="marketing-next-links">
          <Link href="/solutions/buyers">For buyers <ArrowUpRight size={16} aria-hidden="true" /></Link>
          <Link href="/solutions/suppliers">For suppliers <ArrowUpRight size={16} aria-hidden="true" /></Link>
          <Link href="/solutions/trade-intelligence">Trade intelligence <ArrowUpRight size={16} aria-hidden="true" /></Link>
          <Link href="/features">Product features <ArrowUpRight size={16} aria-hidden="true" /></Link>
        </div>
      </section>
    </article>
  );
}

export function HomeMarketingIntro() {
  return (
    <section className="home-marketing-intro" aria-labelledby="home-marketing-title">
      <div>
        <p className="marketing-kicker">For buyers and suppliers</p>
        <h2 id="home-marketing-title">A practical path from research to quotation</h2>
        <p>Explore how agricultural sourcing teams can compare evidence, organize shortlists and coordinate RFQs.</p>
      </div>
      <div className="home-marketing-links">
        <Link href="/solutions/buyers">Buyer solutions <ArrowUpRight size={16} aria-hidden="true" /></Link>
        <Link href="/solutions/suppliers">Supplier solutions <ArrowUpRight size={16} aria-hidden="true" /></Link>
        <Link href="/features">Explore features <ArrowRight size={16} aria-hidden="true" /></Link>
      </div>
    </section>
  );
}
