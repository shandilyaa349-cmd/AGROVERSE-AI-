"use client";

import { useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import type { PublicPriceRow } from "@/lib/ask-types";
import { saveWorkspaceRfqFields } from "@/lib/trade-draft";

function sourceUrl(value: string) {
  try {
    const url = new URL(value);
    return ["http:", "https:"].includes(url.protocol) && !url.username && !url.password ? url.href : null;
  } catch { return null; }
}

function comparisonKey(row: PublicPriceRow) {
  return [row.product, row.currency, row.unit, row.basis].map(s => s.trim().toLowerCase().replace(/\s+/g, " ")).join("|");
}

export function AskPriceComparison({ rows, canDraft }: { rows: PublicPriceRow[]; canDraft: boolean }) {
  const [selected, setSelected] = useState<number[]>([]);
  const [quantity, setQuantity] = useState("");
  const [notice, setNotice] = useState("");
  const router = useRouter();
  const validSelection = useMemo(() => selected.filter(i => Boolean(rows[i])), [selected, rows]);
  const first = rows[validSelection[0]];
  const amount = Number(quantity);
  const validAmount = quantity.trim() !== "" && Number.isFinite(amount) && amount > 0 && amount <= 1e12;

  function toggle(i: number) {
    setNotice("");
    setSelected(previous => previous.includes(i) ? previous.filter(n => n !== i) : [...previous, i].slice(0, 4));
  }

  function draft(row: PublicPriceRow) {
    const knownUnit = /^(?:kg|kilograms?|mt|metric\s+ton(?:ne)?s?|tonnes?)$/i.test(row.unit);
    if (saveWorkspaceRfqFields({ commodity: row.commodity, quantity: validAmount && knownUnit ? `${quantity} ${row.unit}` : "",
      specifications: `Please quote ${row.product}${validAmount ? `, requested quantity ${quantity} ${row.unit}` : ""}. Reference listing: ${row.source_url}. Confirm MOQ, delivery basis, lead time and validity.` })) {
      router.push("/rfqs?compose=1&from_ask=1");
    } else setNotice("Unable to open the draft. Please create an RFQ manually.");
  }

  return <section className="my-4 rounded-xl border border-line bg-paper p-4" aria-label="Supplier price comparison">
    <h2 className="text-lg font-semibold text-ink">Compare published prices</h2>
    <p className="mt-1 text-sm text-muted">Select up to four matching listings. Prices are indicative and exclude unlisted charges.</p>
    <div className="mt-3 overflow-x-auto" role="region" aria-label="Published price listings" tabIndex={0}>
      <table className="w-full text-start text-sm">
        <thead><tr>{["Select", "Supplier / source", "Product", "Price", "MOQ", "Basis", "Checked", "Actions"].map(h => <th key={h} scope="col" className="p-2">{h}</th>)}</tr></thead>
        <tbody>{rows.map((row, i) => {
          const href = sourceUrl(row.source_url);
          const usable = row.unit_price !== null && Number.isFinite(row.unit_price) && row.unit_price > 0 &&
            row.unit.toLowerCase() !== "not stated" && !row.unusual;
          const compatible = !first || comparisonKey(first) === comparisonKey(row);
          const checked = validSelection.includes(i);
          return <tr key={`${row.source_url}-${i}`} className="border-t border-line align-top">
            <td className="p-2"><input type="checkbox" aria-label={`Compare ${row.supplier} ${row.product} ${row.price}`}
              checked={checked} disabled={!checked && (!usable || !compatible || validSelection.length >= 4)} onChange={() => toggle(i)} /></td>
            <td className="p-2 font-medium">{row.supplier}</td><td className="p-2">{row.product}</td>
            <td className="p-2">{row.price}{row.unusual && <span className="block text-warning">Verify unusual value</span>}</td>
            <td className="p-2">{row.moq}</td><td className="p-2">{row.basis}</td><td className="p-2">{row.checked_at}</td>
            <td className="p-2">{href && <a href={href} target="_blank" rel="noopener noreferrer" className="underline">Source</a>}
              {canDraft && <button type="button" className="mt-1 block underline" onClick={() => draft(row)}>Draft RFQ</button>}</td>
          </tr>;
        })}</tbody>
      </table>
    </div>
    {first && <div className="mt-4 rounded-lg border border-line p-3">
      <label className="block text-sm font-medium">Quantity in {first.unit}
        <input className="mt-1 block rounded border border-line bg-paper p-2" type="number" min="0" step="any"
          value={quantity} onChange={e => setQuantity(e.target.value)} placeholder="Enter quantity" /></label>
      <p className="mt-2 text-xs text-muted">Only identical listed product, currency, unit and price basis can be selected. Confirm MOQ and delivery terms before ordering.</p>
      {validAmount && <ul className="mt-2 space-y-1 text-sm">{validSelection.map(i => {
        const row = rows[i];
        return <li key={i}>{row.supplier} · estimated goods value · {row.currency} {((row.unit_price || 0) * amount).toLocaleString(undefined, { maximumFractionDigits: 2 })}</li>;
      })}</ul>}
      <button type="button" className="mt-2 text-sm underline" onClick={() => { setSelected([]); setQuantity(""); }}>Clear comparison</button>
    </div>}
    {notice && <p role="alert" className="text-warning">{notice}</p>}
  </section>;
}
