"use client";

import type { ProductOut } from "@/lib/types";
import { getCountryName } from "@/lib/constants";
import Link from "next/link";

export function SupplierComparison({ products, onRemove, onSave }: {
  products: ProductOut[];
  onRemove: (id: string) => void;
  onSave: (product: ProductOut) => void;
}) {
  if (!products.length) return null;
  const rows: Array<[string, (p: ProductOut) => string]> = [
    ["Commodity", p => p.title],
    ["HS code", p => p.hs_code || "Not provided"],
    ["Origin", p => p.origin_country ? getCountryName(p.origin_country) : "Not provided"],
    ["MOQ", p => p.moq != null ? p.moq + " " + p.unit : "Not provided"],
    ["Indicative price", p => p.price_min_usd != null || p.price_max_usd != null
      ? "USD " + (p.price_min_usd ?? p.price_max_usd) + (p.price_min_usd != null && p.price_max_usd != null ? " – " + p.price_max_usd : "") + " / " + p.unit
      : "Not provided"],
    ["Grade", p => p.variety_grade || "Not provided"],
    ["Packaging", p => p.packaging_details || "Not provided"],
    ["Certifications declared", p => p.certifications?.join(", ") || "Not provided"],
    ["Company verification", p => p.company_verification_status || p.supplier_verification_status || "Unverified"],
    ["Availability declared", p => p.availability_status?.replaceAll("_", " ") || "Not provided"],
  ];
  return <section className="finder-comparison" aria-label="Supplier comparison">
    <div className="finder-section-heading"><div><h2>Compare suppliers</h2><p>Compare up to four listing records. Missing fields need confirmation.</p></div></div>
    <div className="finder-table-wrap" tabIndex={0} aria-label="Supplier comparison table">
      <table><thead><tr><th scope="col">Specification</th>{products.map(p => <th key={p.id} scope="col">
        {p.company_name || p.supplier_name || "Supplier"}{p.is_demo && <small> · Demo</small>}
      </th>)}</tr></thead><tbody>
        {rows.map(([label, value]) => <tr key={label}><th scope="row">{label}</th>{products.map(p =>
          <td key={p.id} className={value(p) === "Not provided" ? "finder-missing" : ""}>{value(p)}</td>)}</tr>)}
        <tr><th scope="row">Actions</th>{products.map(p => <td key={p.id}><div className="finder-actions">
          <button className="btn-secondary" onClick={() => onSave(p)}>Save listing</button>
          <Link className="btn-secondary" href={"/products/" + p.id}>View listing</Link>
          <button className="finder-text-button" onClick={() => onRemove(p.id)}>Remove</button>
        </div></td>)}</tr>
      </tbody></table>
    </div>
  </section>;
}
