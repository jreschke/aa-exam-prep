import { unzipSync, strFromU8 } from "fflate";

const normalize = (value: string) => value.toLowerCase().replace(/[^a-z0-9]/g, "");

export function wordText(data: ArrayBuffer) {
  // Only read document text. Never render embedded HTML, macros or remote content.
  const xml = unzipSync(new Uint8Array(data), {
    filter: e => e.name === "word/document.xml" && e.originalSize < 16_000_000,
  })["word/document.xml"];
  if (!xml) throw new Error("Missing Word document");
  const source = strFromU8(xml);
  if (/<!DOCTYPE/i.test(source)) throw new Error("Unsupported document");
  const parsed = new DOMParser().parseFromString(source, "application/xml");
  if (parsed.querySelector("parsererror")) throw new Error("Invalid Word XML");
  const paragraphs = Array.from(parsed.getElementsByTagNameNS("*", "p"));
  return paragraphs.map(p => Array.from(p.getElementsByTagNameNS("*", "t")).map(t => t.textContent).join("")).join("\n\n");
}

export function locate(text: string, anchors: string[]) {
  const offsets: number[] = [];
  for (let i = 0; i < text.length; i++) if (/[a-z0-9]/i.test(text[i])) offsets.push(i);
  const normalized = normalize(text);
  const hits = anchors.map(a => normalized.indexOf(a)).filter(i => i >= 0);
  if (!hits.length) return null;
  const start = hits[Math.floor(hits.length / 2)];
  return { text, score: hits.length, start: offsets[start], end: offsets[start + 59] + 1 };
}

export async function matchGuide(files: File[], title: string, anchors: string[]) {
  const candidates = files.filter(f => /\.docx$/i.test(f.name) &&
    normalize(f.name.slice(0,-5)) === normalize(title));
  if (!candidates.length) throw new Error("Choose a folder containing “" + title + ".docx”.");
  const matches: NonNullable<ReturnType<typeof locate>>[] = [];
  for (const file of candidates) {
    try {
      if (file.size > 100_000_000) continue;
      const match = locate(wordText(await file.arrayBuffer()), anchors);
      if (match && !matches.some(m => m.text === match.text)) matches.push(match);
    } catch { /* Another same-name candidate may still be readable. */ }
  }
  matches.sort((a,b) => b.score - a.score);
  if (!matches.length) throw new Error("Couldn’t match the cited passage. Select the original Word guide.");
  if (matches[1]?.score === matches[0].score) throw new Error("Multiple versions match. Use Choose files to select one Word guide.");
  return matches[0];
}
