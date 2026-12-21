export type AnswerBlock =
  | { kind: "paragraph" | "heading" | "code"; text: string }
  | { kind: "rule" }
  | { kind: "list"; ordered: boolean; start: number; items: string[] }
  | { kind: "table"; headers: string[]; rows: string[][] };

function cells(line: string): string[] {
  return line.trim().replace(/^\||\|$/g, "").split(/(?<!\\)\|/)
    .map(cell => cell.trim().replace(/\\\|/g, "|"));
}

function listItem(line: string) {
  return line.match(/^\s{0,3}(?:(\d+)[.)]|([-*+]))\s+(.+)$/);
}

// Parse the small Markdown subset used in ASK answers. Text is rendered as React text.
export function parseAskAnswer(content: string): AnswerBlock[] {
  const lines = content.split(/\r?\n/);
  const blocks: AnswerBlock[] = [];
  const tableAt = (i: number) => lines[i]?.includes("|") && i + 1 < lines.length &&
    cells(lines[i + 1]).every(cell => /^:?-{3,}:?$/.test(cell));
  const special = (i: number) => /^\s*```|^#{1,6}\s|^\s*---+\s*$/.test(lines[i]) ||
    Boolean(listItem(lines[i])) || tableAt(i);
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    if (!line.trim()) continue;
    if (/^\s*```/.test(line)) {
      const code: string[] = [];
      while (++i < lines.length && !/^\s*```/.test(lines[i])) code.push(lines[i]);
      blocks.push({ kind: "code", text: code.join("\n") });
    } else if (tableAt(i)) {
      const headers = cells(line);
      const rows: string[][] = [];
      i += 2;
      while (i < lines.length && lines[i].includes("|") && lines[i].trim()) rows.push(cells(lines[i++]));
      i--;
      blocks.push({ kind: "table", headers, rows });
    } else if (/^#{1,6}\s/.test(line)) {
      blocks.push({ kind: "heading", text: line.replace(/^#{1,6}\s+/, "") });
    } else if (/^\s*---+\s*$/.test(line)) {
      blocks.push({ kind: "rule" });
    } else if (listItem(line)) {
      const first = listItem(line)!;
      const ordered = Boolean(first[1]);
      const items = [first[3]];
      while (i + 1 < lines.length) {
        const next = listItem(lines[i + 1]);
        if (!next || Boolean(next[1]) !== ordered ||
            (ordered && Number(next[1]) !== Number(first[1]) + items.length)) break;
        items.push(next[3]); i++;
      }
      blocks.push({ kind: "list", ordered, start: ordered ? Number(first[1]) : 1, items });
    } else {
      const paragraph = [line.trim()];
      while (i + 1 < lines.length && lines[i + 1].trim() && !special(i + 1)) paragraph.push(lines[++i].trim());
      blocks.push({ kind: "paragraph", text: paragraph.join(" ") });
    }
  }
  return blocks;
}
