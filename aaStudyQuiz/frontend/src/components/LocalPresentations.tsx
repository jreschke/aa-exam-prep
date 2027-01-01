import { createContext, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { useAuth } from "@/lib/useAuth";
import styles from "./SourceReference.module.css";

type Library = { enabled: boolean; files: File[]; notice: string };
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
  const { library: { enabled, files, notice }, update } = useContext(LibraryContext);
  const input = useRef<HTMLInputElement>(null);
  const folder = files[0]?.webkitRelativePath?.split("/")[0];
  return <div className={styles.folder}>
    <label>
      <input type="checkbox" role="switch" checked={enabled}
        onChange={e => update({ ...empty, enabled: e.target.checked })} />
      Use PDFs from my device
    </label>
    {enabled && <>
      <div>Choose a folder containing your course PDFs. Files stay on this device.
        Select the folder again after reloading or signing out.</div>
      <input type="file" hidden multiple accept=".pdf" aria-label="Local course PDFs"
        ref={input} {...{ webkitdirectory: "" }}
        onChange={e => {
          const selected = Array.from(e.currentTarget.files ?? []).filter(f => /\.pdf$/i.test(f.name) && !f.name.startsWith("._"));
          e.currentTarget.value = "";
          if (selected.length) update({ enabled, files: selected, notice: "" });
          else update({ enabled, files, notice: "No PDFs found. Choose another folder." });
        }} />
      <div role="status">
        {files.length > 0 && <div>{folder || "Selected files"} · {files.length} PDF{files.length === 1 ? "" : "s"}</div>}
        {notice}
      </div>
      <button type="button" onClick={() => input.current?.click()}>{files.length ? "Change folder" : "Choose folder"}</button>
    </>}
  </div>;
}

function stem(value: string) {
  return value.normalize("NFC").replace(/\.pdf$/i, "").trim().toLowerCase().replace(/['’_]/g, "_");
}

// Check only candidate names, then compare the full file to the registered revision.
// Never transmit a filename, path, computed digest or file contents.
export async function findLocalPdf(files: File[], title: string, revision: string, signal: AbortSignal) {
  const candidates = files.filter(f => stem(f.name) === stem(title));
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
