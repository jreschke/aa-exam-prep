import { createContext, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { useAuth } from "@/lib/useAuth";
import styles from "./SourceReference.module.css";

import { chooseDirectory, droppedFiles, isCourseFile } from "@/lib/courseFiles";

type Library = { folder?: string; enabled: boolean; files: File[]; notice: string };
const empty: Library = { enabled: false, files: [], notice: "" };
const LibraryContext = createContext<{
  library: Library;
  update: (value: Library) => void;
}>({ library: empty, update: () => {} });

export function LocalPresentations({ children }: { children: ReactNode }) {
  const { user } = useAuth();
  const key = user ? "aa-local-pdfs:" + user.id : "";
  const [state, setState] = useState({ key: "", library: empty });
  useEffect(() => {
    let enabled = false;
    try { enabled = !!key && localStorage.getItem(key) === "on"; } catch { /* private browsing */ }
    setState({ key, library: { ...empty, enabled } });
  }, [key]);

  function update(library: Library) {
    setState({ key, library });
    try {
      if (key) localStorage.setItem(key, library.enabled ? "on" : "off");
    } catch { /* Keep this session usable without storage. */ }
  }
  return <LibraryContext.Provider value={{ library: key && key === state.key ? state.library : empty, update }}>
    {children}
  </LibraryContext.Provider>;
}

export function useLocalLibrary() {
  return useContext(LibraryContext).library;
}

export function FolderSettings() {
  const { library, update } = useContext(LibraryContext);
  const { enabled, files, notice, folder } = library;
  const input = useRef<HTMLInputElement>(null);
  const individual = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [drag, setDrag] = useState(false);
  const pdfs = files.filter(f => /\.pdf$/i.test(f.name)).length;

  function select(items: File[], name = "") {
    const selected = items.filter(f => isCourseFile(f.name));
    if (!selected.length) {
      update({ ...library, notice: "No readable PDFs or Word documents found. Try Choose files instead." });
    } else {
      update({ enabled: true, files: selected, folder: name, notice: "" });
    }
  }

  async function scan(transfer?: DataTransfer) {
    if (busy) return;
    setBusy(true);
    try {
      const result = await (transfer ? droppedFiles(transfer) : chooseDirectory());
      if (result) select(result.files, result.name);
      else if (input.current && "webkitdirectory" in input.current) input.current.click();
      else update({ ...library, notice: "Folder selection is unavailable here. Drop a folder or choose files." });
    } catch (err) {
      if (!(err instanceof DOMException && err.name === "AbortError"))
        update({ ...library, notice: "Couldn’t read that folder. Try dropping it here or choosing files." });
    } finally { setBusy(false); }
  }

  function picked(target: HTMLInputElement, directory: boolean) {
    const items = Array.from(target.files ?? []);
    target.value = "";
    if (!items.length) return;
    const path = items[0].webkitRelativePath;
    if (directory && !path) {
      update({ ...library, notice: "Your browser selected a document. Drag the folder here, or use Choose files." });
    } else select(items, path?.split("/")[0]);
  }

  return <div className={styles.folder}>
    <label>
      <input type="checkbox" role="switch" checked={enabled} disabled={busy}
        onChange={e => update({ ...empty, enabled: e.target.checked })} />
      Use course files from my device
    </label>
    {enabled && <>
      <input type="file" hidden aria-label="Course folder" ref={input}
        {...{ webkitdirectory: "", directory: "" }} onChange={e => picked(e.currentTarget, true)} />
      <input type="file" hidden multiple accept=".pdf,.docx" aria-label="Local course files"
        ref={individual} onChange={e => picked(e.currentTarget, false)} />
      <div className={styles.drop} data-drag={drag}
        onDragOver={e => { e.preventDefault(); setDrag(true); }}
        onDragLeave={() => setDrag(false)}
        onDrop={e => { e.preventDefault(); setDrag(false); void scan(e.dataTransfer); }}>
        <strong>Drop your course folder here</strong>
        <div>Includes PDFs and Word documents (.docx) in subfolders.</div>
        <button type="button" disabled={busy} onClick={() => void scan()}>{files.length ? "Change folder" : "Choose folder"}</button>
        <button type="button" disabled={busy} onClick={() => individual.current?.click()}>Choose files</button>
      </div>
      <div role="status">
        {busy && <div>Reading folder…</div>}
        {!!files.length && <div>{folder || "Selected files"} · {pdfs} PDF{pdfs === 1 ? "" : "s"} · {files.length - pdfs} DOCX</div>}
        {notice}
      </div>
      <div>If the picker opens a folder, drag it here from Finder. Files stay on this device.
        Reselect after reloading or signing out.</div>
    </>}
  </div>;
}

function stem(value: string) {
  return value.normalize("NFC").replace(/\.pdf$/i, "").trim().toLowerCase().replace(/['’_]/g, "_");
}

// Check only candidate names, then compare the full file to the registered revision.
// Never transmit a filename, path, computed digest or file contents.
export async function findLocalPdf(files: File[], title: string, revision: string, signal: AbortSignal) {
  const candidates = files.filter(f => /\.pdf$/i.test(f.name) && stem(f.name) === stem(title));
  if (!candidates.length) throw new Error("No matching filename. Choose the folder containing “" + title + ".pdf”.");
  for (const file of candidates) {
    if (signal.aborted) return;
    const bytes = await file.arrayBuffer();
    const hash = await crypto.subtle.digest("SHA-256", bytes);
    const hex = Array.from(new Uint8Array(hash), n => n.toString(16).padStart(2, "0")).join("");
    if (hex === revision) return bytes;
  }
  throw new Error("This copy differs from the cited PDF. Choose a folder with the original version.");
}
