import { WordGuide } from "./WordGuide";
import { findLocalPdf, FolderSettings, useLocalLibrary } from "./LocalPresentations";
import { useEffect, useRef, useState } from "react";
import type { PDFDocumentProxy, PDFDocumentLoadingTask, RenderTask } from "pdfjs-dist";
import { useRouter } from "next/router";
import { api } from "@/lib/apiClient";
import { colors } from "@/lib/theme";
import styles from "./SourceReference.module.css";

export function SourceReference({ citation, warned }: { citation: Record<string, unknown>; warned: boolean }) {
  const trigger = useRef<HTMLButtonElement>(null);
  const [open, setOpen] = useState(false);
  const { title, page, viewer, source_resource_id: id, page_count: count, matched } = citation;
  const locator = String(citation.locator ?? "");
  const part = locator.match(/part (\d+)$/i)?.[1];
  const label = typeof title === "string" && title ? title : "Source document";
  const library = useLocalLibrary();
  const revision = library.enabled ? citation.local_revision : viewer;
  const guide = citation.guide_question;
  const canReadGuide = typeof guide === "string" && library.enabled && library.files.length > 0;
  const canOpen = (!library.enabled || library.files.length > 0) && typeof revision === "string" && typeof id === "string" && typeof page === "number" && matched === true;
  return <aside className={styles.source} aria-label="Question source">
    <div className={styles.caption}>Source reference</div>
    <strong>{label}</strong>
    <div style={{ marginTop: 4 }}>
      {typeof page === "number" ? `PDF page ${page}${count ? " of " + count : ""}${matched ? "" : " · Page match pending"}`
        : title ? (part ? `Text part ${part} · No verified page` : "Page not yet verified") : locator || "Reference unavailable"}
    </div>
    {canOpen && <button ref={trigger} className={styles.open} onClick={() => setOpen(true)}>{library.enabled ? "View local PDF" : "View source"}</button>}
    {canReadGuide && <button className={styles.open} onClick={() => setOpen(true)}>View local Word guide</button>}
    {(typeof citation.local_revision === "string" || typeof guide === "string") && <FolderSettings />}
    {open && canReadGuide && <WordGuide files={library.files} title={label} question={guide} close={() => setOpen(false)} />}
    {warned && <div style={{ color: colors.textMuted, marginTop: 8 }}>AI-generated · Verify against the source</div>}
    {open && canOpen && <Viewer id={id} revision={revision} files={library.enabled ? library.files : undefined} start={page} title={label} close={() => { setOpen(false); requestAnimationFrame(() => trigger.current?.focus({ preventScroll: true })); }} />}
  </aside>;
}

function Viewer({ id, revision, files, start, title, close }: {
  id: string; revision: string; files?: File[]; start: number; title: string; close: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const [doc, setDoc] = useState<PDFDocumentProxy>();
  const [page, setPage] = useState(start);
  const [zoom, setZoom] = useState(1);
  const [error, setError] = useState("");
  const [ready, setReady] = useState(false);
  const [text, setText] = useState("");
  const assets = useRouter().basePath + "/pdfjs/";

  useEffect(() => {
    const el = dialog.current!;
    el.showModal();
    const overflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const controller = new AbortController();
    let task: PDFDocumentLoadingTask | undefined;
    async function load() {
      const pdf = await import("pdfjs-dist");
      let data: ArrayBuffer | undefined;
      if (files) {
        const access = await api.checkLocalAccess(id, revision, controller.signal);
        if (!access.allowed || controller.signal.aborted) return;
        try {
          data = await findLocalPdf(files, title, revision, controller.signal);
        } catch (err) {
          if (!controller.signal.aborted) setError(err instanceof Error && err.name === "Error"
            ? err.message : "Couldn’t read your file. Select the folder again.");
          return;
        }
      } else {
        data = await api.presentation(id, revision, controller.signal);
      }
      if (!data) return;
      if (controller.signal.aborted) return;
      pdf.GlobalWorkerOptions.workerSrc = assets + "pdf.worker.min.mjs";
      task = pdf.getDocument({ data, cMapUrl: assets + "cmaps/",
        cMapPacked: true, standardFontDataUrl: assets + "standard_fonts/", wasmUrl: assets + "wasm/" });
      const loaded = await task.promise;
      if (!controller.signal.aborted) setDoc(loaded);
    }
    load().catch(() => { if (!controller.signal.aborted) setError("Couldn’t open this presentation. Check your access and try again."); });
    return () => { controller.abort(); void task?.destroy(); el.close(); document.body.style.overflow = overflow; };
  }, [assets, id, revision, title, files]);

  useEffect(() => {
    if (!doc) return;
    let stopped = false;
    let task: RenderTask | undefined;
    setReady(false);
    setText("");
    async function draw(pdf: PDFDocumentProxy) {
      const sheet = await pdf.getPage(page);
      if (stopped) return;
      const view = canvas.current!;
      const base = sheet.getViewport({ scale: 1 });
      const viewport = sheet.getViewport({ scale: Math.min(1800 * zoom / base.width, 3500 / Math.max(base.width, base.height)) });
      view.width = viewport.width;
      view.height = viewport.height;
      view.parentElement!.scrollTop = view.parentElement!.scrollLeft = 0;
      task = sheet.render({ canvas: view, viewport });
      await task.promise;
      if (stopped) return;
      setReady(true);
      const content = await sheet.getTextContent().catch(() => null);
      if (!stopped && content) setText(content.items.map(item => "str" in item ? item.str : "").join(" "));
    }
    draw(doc).catch(() => { if (!stopped) setError("Couldn’t open this presentation. Check your access and try again."); });
    return () => { stopped = true; task?.cancel(); };
  }, [doc, page, zoom]);

  return <dialog ref={dialog} className={styles.viewer} aria-labelledby="presentation-title"
      onCancel={e => { e.preventDefault(); close(); }}>
    <div className={styles.bar}>
      <strong id="presentation-title" style={{ flex: 1 }}>{title}</strong>
      <button onClick={close}>Close</button>
    </div>
    <div className={styles.stage}>
      {error ? <p role="alert">{error}</p> :
        !ready && <p role="status">Loading page {page}…</p>}
      <canvas ref={canvas} aria-label={text || "PDF page " + page}
        style={{ width: zoom * 100 + "%", display: ready && !error ? "block" : "none" }} />
    </div>
    <div className={styles.bar}>
      <button disabled={page <= 1 || !doc} onClick={() => setPage(page - 1)}>Previous</button>
      <span aria-live="polite">Page {page} of {doc?.numPages ?? "…"}</span>
      <button disabled={!doc || page >= doc.numPages} onClick={() => setPage(page + 1)}>Next</button>
      <button disabled={zoom <= 1} aria-label="Zoom out" onClick={() => setZoom(zoom - .5)}>−</button>
      <button disabled={zoom >= 3} aria-label="Zoom in" onClick={() => setZoom(zoom + .5)}>+</button>
      <button onClick={() => { setPage(start); setZoom(1); }}>Cited page {start}</button>
    </div>
  </dialog>;
}
