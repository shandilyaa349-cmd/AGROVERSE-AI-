// Generate original, editable AGROVERSE brand concepts and local raster exports.
import { createRequire } from "node:module";
import { mkdir, writeFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const require = createRequire(path.join(root, "frontend", "package.json"));
const sharp = require("sharp");
const publicDir = path.join(root, "frontend", "public");
const brandDir = path.join(publicDir, "brand");
const templates = path.join(root, "docs", "brand", "templates");
const forest = "#254B35", deep = "#183B29", ivory = "#F7F6F1", gold = "#C18328";
const concepts = {
  "field-meridian": (ink, accent) =>
    '<path d="M31 38C20 37 14 30 14 21c9 0 16 6 18 15M33 30c2-10 8-16 18-17-1 11-7 18-18 20" fill="' + ink + '"/>' +
    '<path d="M32 29v13M13 44q19-11 38 0M18 50q14-8 28 0" fill="none" stroke="' + ink + '" stroke-width="3.2" stroke-linecap="round"/>' +
    '<circle cx="47" cy="11" r="3" fill="' + accent + '"/>',
  "trade-rows": (ink, accent) =>
    '<path d="M13 43c10-13 19-19 37-25M13 50c12-11 23-17 38-21M24 52c8-6 16-10 27-13" fill="none" stroke="' + ink + '" stroke-width="3.8" stroke-linecap="round"/>' +
    '<circle cx="17" cy="24" r="4" fill="' + accent + '"/><circle cx="49" cy="12" r="3" fill="' + ink + '"/>',
  "seed-signal": (ink, accent) =>
    '<path d="M32 11C18 22 15 32 19 41c4 9 14 12 22 6 10-8 8-21-9-36Z" fill="none" stroke="' + ink + '" stroke-width="3.5"/>' +
    '<path d="M25 42l14-17M25 34l8 6" fill="none" stroke="' + ink + '" stroke-width="3" stroke-linecap="round"/>' +
    '<circle cx="40" cy="24" r="4" fill="' + accent + '"/>',
};
function mark(name, dark = false) {
  const bg = dark ? ivory : forest, ink = dark ? forest : ivory;
  return '<rect width="64" height="64" rx="14" fill="' + bg + '"/>' + concepts[name](ink, gold);
}
function svg(w, h, content) {
  return '<svg xmlns="http://www.w3.org/2000/svg" width="' + w + '" height="' + h + '" viewBox="0 0 ' + w + ' ' + h + '">' + content + '</svg>\n';
}
function wordmark(dark) {
  return '<text x="80" y="43" font-family="Arial, sans-serif" font-weight="700" font-size="30" letter-spacing="-1.2" fill="' +
    (dark ? ivory : forest) + '">AGROVERSE <tspan fill="' + (dark ? "#D8A655" : forest) + '">AI</tspan></text>';
}
await Promise.all([mkdir(brandDir, { recursive: true }), mkdir(templates, { recursive: true }),
  mkdir(path.join(publicDir, "icons"), { recursive: true })]);
for (const name of Object.keys(concepts)) {
  for (const dark of [false, true]) {
    const mode = dark ? "dark" : "light";
    await writeFile(path.join(brandDir, name + "-square-" + mode + ".svg"), svg(64, 64, mark(name, dark)));
    await writeFile(path.join(brandDir, name + "-horizontal-" + mode + ".svg"),
      svg(300, 64, mark(name, dark) + wordmark(dark)));
  }
}
const icon = svg(512, 512, '<rect width="512" height="512" fill="' + forest +
  '"/><g transform="translate(64 64) scale(6)">' + concepts["field-meridian"](ivory, "#D8A655") + "</g>");
await writeFile(path.join(publicDir, "icons", "icon.svg"), icon);
for (const [file, size] of [["icon-192.png", 192], ["icon-512.png", 512], ["icon-maskable.png", 512]]) {
  await sharp(Buffer.from(icon)).resize(size, size).png().toFile(path.join(publicDir, "icons", file));
}
const pngs = await Promise.all([16, 32, 48, 256].map(size => sharp(Buffer.from(icon)).resize(size, size).png().toBuffer()));
const header = Buffer.alloc(6 + 16 * pngs.length);
header.writeUInt16LE(1, 2); header.writeUInt16LE(pngs.length, 4);
let offset = header.length;
for (let i = 0; i < pngs.length; i++) {
  const size = [16, 32, 48, 256][i], pos = 6 + 16 * i;
  header[pos] = size === 256 ? 0 : size; header[pos + 1] = header[pos];
  header.writeUInt16LE(1, pos + 4); header.writeUInt16LE(32, pos + 6);
  header.writeUInt32LE(pngs[i].length, pos + 8); header.writeUInt32LE(offset, pos + 12);
  offset += pngs[i].length;
}
await writeFile(path.join(root, "frontend", "src", "app", "favicon.ico"), Buffer.concat([header, ...pngs]));

const social = svg(1200, 630,
  '<rect width="1200" height="630" fill="' + deep + '"/>' +
  '<g opacity=".35" fill="none" stroke="#6C9271" stroke-width="3">' +
  '<path d="M780 630Q900 310 1200 265M825 630Q945 365 1200 320M885 630Q995 425 1200 380M950 630Q1050 485 1200 445"/></g>' +
  '<g transform="translate(70 65) scale(1.2)">' + mark("field-meridian", true) + '</g>' +
  '<text x="160" y="118" fill="' + ivory + '" font-family="Arial, sans-serif" font-weight="700" font-size="37">AGROVERSE AI</text>' +
  '<text x="70" y="300" fill="' + ivory + '" font-family="Arial, sans-serif" font-weight="700" font-size="66">Agricultural trade</text>' +
  '<text x="70" y="380" fill="' + ivory + '" font-family="Arial, sans-serif" font-weight="700" font-size="66">intelligence &amp; sourcing</text>' +
  '<rect x="70" y="450" width="90" height="6" rx="3" fill="#D8A655"/>' +
  '<text x="70" y="520" fill="#DCE9D8" font-family="Arial, sans-serif" font-size="26">India-first supply · International buyers</text>');
await writeFile(path.join(brandDir, "social-preview.svg"), social);
await sharp(Buffer.from(social)).jpeg({ quality: 90 }).toFile(path.join(brandDir, "social-preview.jpg"));
const screenDir = path.join(brandDir, "screens");
await mkdir(screenDir, { recursive: true });
for (const screen of ["home", "ask", "marketplace"]) {
  const source = path.join(root, "docs", "brand", "screens", screen + "-390.png");
  await sharp(source).resize({ width: 700, withoutEnlargement: true }).webp({ quality: 82 })
    .toFile(path.join(screenDir, screen + ".webp"));
}

const themes = [
  ["commodity", "Commodity highlight", "Basmati rice", "Review origin and specifications"],
  ["education", "Trade education", "Read an RFQ", "Check quantity, terms and destination"],
  ["feature", "Feature announcement", "Explore ASK AI", "Review sources and limitations"],
  ["sourcing", "Sourcing guide", "Compare suppliers", "Review evidence and minimum orders"],
  ["insight", "Trade intelligence", "India–UAE rice", "Check source dates and reporting periods"],
  ["update", "Company update", "Product update", "Add an approved update here"],
  ["demo", "Product demonstration", "From search to shortlist", "Synthetic workflow example"],
];
for (const [slug, category, headline, detail] of themes) {
  for (const [format, width, height] of [["landscape", 1200, 627], ["square", 1080, 1080]]) {
    const content = svg(width, height,
      '<rect width="100%" height="100%" fill="' + ivory + '"/>' +
      '<rect width="100%" height="18" fill="' + forest + '"/>' +
      '<g transform="translate(65 60) scale(.8)">' + mark("field-meridian") + '</g>' +
      '<text x="130" y="101" fill="' + forest + '" font-family="Arial, sans-serif" font-size="27" font-weight="700">AGROVERSE AI</text>' +
      '<text x="65" y="' + Math.round(height * .35) + '" fill="' + forest + '" font-family="Arial, sans-serif" font-size="22" font-weight="700">' + category.toUpperCase() + '</text>' +
      '<text x="65" y="' + Math.round(height * .51) + '" fill="#20291F" font-family="Arial, sans-serif" font-size="52" font-weight="700">' + headline + '</text>' +
      '<rect x="65" y="' + Math.round(height * .57) + '" width="70" height="5" rx="2" fill="' + gold + '"/>' +
      '<text x="65" y="' + Math.round(height * .69) + '" fill="#4B5548" font-family="Arial, sans-serif" font-size="26">' + detail + '</text>' +
      '<text x="65" y="' + Math.round(height * .91) + '" fill="#586254" font-family="Arial, sans-serif" font-size="18">DRAFT · Replace text and verify sources before use</text>');
    await writeFile(path.join(templates, slug + "-" + format + ".svg"), content);
  }
}
console.log("Generated three logo concepts, PWA icons, favicon, social preview and editable social templates.");
