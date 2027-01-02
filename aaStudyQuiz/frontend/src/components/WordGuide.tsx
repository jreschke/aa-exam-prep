import { useEffect, useRef, useState } from "react";
import { api } from "@/lib/apiClient";
import type { matchGuide } from "@/lib/wordGuide";
import styles from "./SourceReference.module.css";

export function WordGuide({ files, title, question, close }: {
  files: File[]; title: string; question: string; close: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const highlight = useRef<HTMLElement>(null);
  const [guide, setGuide] = useState<Awaited<ReturnType<typeof matchGuide>>>();
  const [notice, setNotice] = useState("Finding the cited passage…");
  useEffect(() => {
    const el = dialog.current!;
    el.showModal();
    const controller = new AbortController();
    async function load() {
      const { anchors } = await api.guideAnchors(question, controller.signal);
      const { matchGuide } = await import("@/lib/wordGuide");
      if (controller.signal.aborted) return;
      try {
        const result = await matchGuide(files, title, anchors);
        if (!controller.signal.aborted) setGuide(result);
      } catch (error) {
        if (!controller.signal.aborted) setNotice(error instanceof Error ? error.message : "Couldn’t read this file.");
      }
    }
    load().catch(() => { if (!controller.signal.aborted) setNotice("Guide unavailable. Check your access and try again."); });
    return () => { controller.abort(); el.close(); };
  }, [files, title, question]);
  function returnToText() { highlight.current?.scrollIntoView({block:"center"}); }
  useEffect(returnToText, [guide]);
  return <dialog className={styles.viewer} ref={dialog} aria-label={title}
    onCancel={event => { event.preventDefault(); close(); }}>
    <div className={styles.bar}>
      <strong style={{flex:1}}>{title} · Word text</strong>
      {guide && <button onClick={returnToText}>Cited text</button>}
      <button onClick={close}>Close</button>
    </div>
    <div className={styles.stage} style={{whiteSpace:"pre-wrap",padding:24,fontSize:17,lineHeight:1.6}}>
      {guide ? <>{guide.text.slice(0,guide.start)}<mark ref={highlight}>{guide.text.slice(guide.start,guide.end)}</mark>{guide.text.slice(guide.end)}</>
        : <div role="status">{notice}</div>}
    </div>
  </dialog>;
}
