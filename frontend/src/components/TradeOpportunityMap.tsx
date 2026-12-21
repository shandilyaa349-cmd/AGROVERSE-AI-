"use client";

import { useState } from "react";
import countries from "@/lib/trade-map.json";

export default function TradeMap({ origin, markets, onChange, valid }: {
  origin: string; markets: string[]; onChange: (code: string) => void; valid: string[];
}) {
  const [selected, setSelected] = useState("");
  const start = countries.find(c => c.code === origin);
  return <section className="op-panel">
    <h2>Trade map</h2>
    <p>Select a country on the map or use the market controls. Boundaries follow Natural Earth.</p>
    <svg className="op-map" viewBox="0 0 720 360" aria-hidden="true">
      {countries.map(c => <path key={c.code} d={c.path}
        className={c.code === origin ? "op-origin" : markets.includes(c.code) ? "op-market" : "op-land"}
        onClick={() => { if (valid.includes(c.code) && c.code !== origin) { setSelected(c.name); onChange(c.code); } }} />)}
      {start && markets.map(code => {
        const end = countries.find(c => c.code === code);
        return end ? <line key={code} x1={start.x} y1={start.y} x2={end.x} y2={end.y} className="op-lane-line" /> : null;
      })}
    </svg>
    <p className="op-muted">Origin in gold · selected markets in green. {selected && "Last selected: " + selected}</p>
    <details><summary>Accessible country selection</summary>
      <div className="op-checks">{valid.filter(c => c !== origin).map(c => <label key={c}>
        <input type="checkbox" checked={markets.includes(c)} disabled={!markets.includes(c) && markets.length >= 4}
          onChange={() => onChange(c)} /> {c}
      </label>)}</div>
    </details>
    <a href="https://www.naturalearthdata.com/downloads/110m-cultural-vectors/110m-admin-0-countries/" target="_blank"
      rel="noopener noreferrer">Natural Earth geographic data</a>
  </section>;
}

