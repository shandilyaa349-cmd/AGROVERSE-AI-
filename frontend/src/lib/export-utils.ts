export function csvCell(value: unknown): string {
  const raw = String(value ?? "");
  const safe = /^[\s]*[=+@-]/.test(raw) ? `'${raw}` : raw;
  return `"${safe.replaceAll('"', '""')}"`;
}

export function downloadTextFile(filename: string, content: string, mimeType: string) {
  const blob = new Blob([content], { type: mimeType });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 5000);
}

export function downloadCsvRows(
  filename: string,
  headers: string[],
  rows: Array<Array<unknown>>
) {
  const csv = [headers, ...rows].map((row) => row.map(csvCell).join(",")).join("\r\n");
  downloadTextFile(filename, `\ufeff${csv}`, "text/csv;charset=utf-8");
}

export function downloadMarkdownReport(filename: string, markdown: string) {
  downloadTextFile(filename, markdown, "text/markdown;charset=utf-8");
}
