/** Incrementally decode SSE lines, including CRLF split across network chunks. */
export function createAskEventParser(onFrame: (frame: { id: string; event: string; data: string }) => void) {
  let buffer = "";
  let id = "";
  let event = "";
  let data: string[] = [];
  let dataSize = 0;

  function line(value: string) {
    if (!value) {
      if (data.length) onFrame({ id, event, data: data.join("\n") });
      id = ""; event = ""; data = []; dataSize = 0;
      return;
    }
    if (value.startsWith(":")) return;
    const colon = value.indexOf(":");
    const field = colon < 0 ? value : value.slice(0, colon);
    const raw = colon < 0 ? "" : value.slice(colon + 1);
    const content = raw.startsWith(" ") ? raw.slice(1) : raw;
    if (field === "id" && !content.includes("\0")) id = content;
    if (field === "event") event = content;
    if (field === "data") {
      dataSize += content.length;
      if (dataSize > 1_048_576) throw new Error("ASK event stream frame exceeds the size limit.");
      data.push(content);
    }
  }

  return (chunk: string, final = false) => {
    buffer += chunk;
    let start = 0;
    for (let i = 0; i < buffer.length; i++) {
      const char = buffer[i];
      if (char !== "\r" && char !== "\n") continue;
      if (char === "\r" && i === buffer.length - 1 && !final) break;
      line(buffer.slice(start, i));
      if (char === "\r" && buffer[i + 1] === "\n") i++;
      start = i + 1;
    }
    buffer = buffer.slice(start);
    if (buffer.length > 1_048_576) {
      throw new Error("ASK event stream frame exceeds the size limit.");
    }
    if (final && (buffer || data.length)) throw new Error("ASK event stream ended inside a frame.");
  };
}
