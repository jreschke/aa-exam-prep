import { HumanReview } from "./HumanReview";
import { useEffect, useRef, useState } from "react";
import { api, type ReviewAction, type ReviewDetail, type ReviewItem, type TaxonomyCategory } from "@/lib/apiClient";
import { SourceReference } from "./SourceReference";
import s from "./ReviewCenter.module.css";

const label: Record<string, string> = {
  drafts: "Replacement drafts", human: "Human verified", deleted: "Deleted", flagged: "My flags", flag: "Flagged",
  replace: "Consider replacing", rewrite: "Rewrite", check: "Check wording", routine: "Other screened",
  held: "Held", passed: "Passed", pending: "Awaiting review", legacy: "Awaiting audit",
  all: "All questions", requests: "Requests", queued: "Queued on Mac", running: "Running",
  stale: "Version changed", failed: "Failed", moved: "Topic changed",
  correct: "Correction", verify: "Verification", categorize: "Topic change",
};
const date = (d: string) => new Date(d).toLocaleString();

function Passage({ text, excerpt }: { text: string; excerpt?: string | null }) {
  const index = excerpt ? text.indexOf(excerpt) : -1;
  if (!excerpt || index < 0) return <>{text}</>;
  return <>{text.slice(0, index)}<mark>{excerpt}</mark>{text.slice(index + excerpt.length)}</>;
}

function Inspector({ id, topics, close, onChange }: {
  id: string; topics: TaxonomyCategory[]; close: () => void; onChange: () => void;
}) {
  const [version, setVersion] = useState<number>();
  const [data, setData] = useState<ReviewDetail>();
  const [target, setTarget] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [reload, setReload] = useState(0);
  const [notice, setNotice] = useState("");
  const refresh = () => setReload(r => r + 1);
  const requestState = data?.requests[0]?.state;
  useEffect(() => {
    if (requestState !== "queued" && requestState !== "running") return;
    const timer = setInterval(() => setReload(r => r + 1), 15000);
    return () => clearInterval(timer);
  }, [requestState]);

  useEffect(() => {
    let live = true;
    setError("");
    api.reviewDetail(id, version).then(d => {
      if (live) {
        setData(d);
        if (requestState && d.requests[0]?.state !== requestState) onChange();
      }
    }).catch(() => { if (live) setError("Couldn’t load this revision. Refresh to try again."); });
    return () => { live = false; };
  }, [id, version, reload]);

  async function submit(action: ReviewAction) {
    if (!data || busy) return;
    const move = action === "categorize";
    const question = move
      ? "Move this question to the selected topic? A new version will stay out of quizzes until verified."
      : action === "correct"
        ? "Queue a rewrite and independent verification? This uses two paid model calls on your Mac."
        : "Queue an automated source check? This uses a paid model call on your Mac.";
    if (!window.confirm(question)) return;
    setBusy(true);
    setError("");
    try {
      await api.reviewAction(id, data.version, action, move ? target : undefined);
      setVersion(undefined);
      setTarget("");
      setNotice(move ? "Topic changed. Queue verification for the new version." : "");
      setData(undefined);
      refresh();
      onChange();
    } catch (e) {
      setError(String(e).includes("409") ? "This item changed or has an active request. Refresh before continuing."
        : "Couldn’t save this request. Refresh to check its status.");
    } finally { setBusy(false); }
  }

  const r = data?.review;
  const v = data?.versions.find(row => row.version === data.version);
  const recent = data?.requests[0];
  const active = recent && ["queued", "running"].includes(recent.state);
  const current = data?.version === data?.current_version;
  return <>
    <div className={s.row}>
      <button disabled={busy} onClick={close}>← Back to questions</button>
      <button disabled={busy} onClick={() => { setVersion(undefined); setData(undefined); refresh(); onChange(); }}>Refresh</button>
    </div>
    {error && <p role="alert">{error}</p>}
    {notice && <p role="status">{notice}</p>}
    {!data && !error && <p role="status">Loading question…</p>}
    {data && r && v && <>
      <div className={s.row}>
        <span className={s.badge} data-state={v.decision}>{label[v.decision ?? (current ? data.review_state : "")] ?? "No review"}</span>
        <strong>{v.topic}</strong>
        <span className={s.meta}>Version {v.version} {current ? "· Current" : "· Historical"}</span>
        {v.quality_score && <span>Quality {v.quality_score}/5</span>}
      </div>
      {current && data.draft && <>
        <h3>Proposed replacement · Unpublished</h3>
        <p>Review the new question and source below. Approval replaces version {data.version} in future quizzes.</p>
        <SourceReference key={"ref-"+data.draft.id} citation={data.draft.citation} warned={false} />
        {!data.draft.ready ? <p role="alert">Approval requires presentation access and a matching source page. Check access and refresh.</p> :
          <HumanReview key={data.draft.id} draftId={data.draft.id} data={{...data, ...data.draft, id:data.id, notes:[]}}
            busy={busy} lock={setBusy} topics={topics} saved={message => {
              setVersion(undefined); setNotice(message); setData(undefined); refresh(); onChange();
            }} />}
        <h3>Original question · Version {data.version}</h3>
      </>}
      {r.reasoning && <div className={s.reason}>
        <strong>{v.decision === "held" ? "Why it was held" : "Review finding"}</strong>
        <p>{r.reasoning}</p>
        <span>{[r.has_incorrect_answer && "Answer flagged", r.is_administrative && "Administrative",
          r.too_easy && "Too easy", r.poorly_written && "Writing issue", r.source_support && "Source support · " + r.source_support].filter(Boolean).join(" · ")}</span>
        <div className={s.meta}>{r.model_name} · {r.prompt_template_id} {r.reviewed_at && " · " + date(r.reviewed_at)}</div>
      </div>}
      {data.screen && <div className={s.reason}>
        <strong>Exam fit · {label[data.screen.priority]}</strong>
        {data.screen.reasons.map(reason => <p key={reason}>{reason}</p>)}
      </div>}
      {data.ratings?.map((rating,i) => Object.values(rating).some(Boolean) && <p key={i}>Your quiz flags · {Object.keys(rating).filter(k => rating[k]).map(k => k.replaceAll("_"," ")).join(", ")}</p>)}
      {data.notes?.map((n,i) => <div className={s.reason} key={i}>
        <strong>{label[n.action]} · {date(n.created_at)}</strong><p>{n.reason}</p>
        {n.source_text && <><strong>Corrected source text</strong><div className={s.quote}>{n.source_text}</div></>}
      </div>)}
      <h3>{data.stem}</h3>
      <ol className={s.answers}>
        {data.options.map((o, i) => <li key={i} className={o.is_correct ? s.key : ""}>
          <b>{o.id.toUpperCase()}</b> {o.text} {o.is_correct && <strong> · Marked answer</strong>}
        </li>)}
      </ol>
      <p><strong>Explanation</strong> · {data.explanation}</p>
      <SourceReference key={data.version} citation={data.citation} warned={data.status === "warned"} />
      {current && data.review_state !== "deleted" && <HumanReview key={"manual-"+data.version} data={data} topics={topics}
        busy={busy} lock={setBusy} saved={message => {
          setVersion(undefined); setNotice(message); setData(undefined); refresh(); onChange();
        }} />}
      <h3>Evidence comparison</h3>
      {!data.access ? <p>Presentation approval is required to read the source and reviewer excerpt.</p>
        : !data.passage ? <p>{data.source_changed ? "The source has changed since this review." : "No unique, cleared passage is available for this version."}</p>
        : <div className={s.compare}>
          <div><strong>Reviewer excerpt</strong>
            <p className={s.meta}>{r.matched === null ? "No comparison saved" : r.matched ? "Exact match" : "No exact match"}</p>
            <div className={s.quote}>{r.excerpt ?? (v.decision ? "No excerpt was saved for this review." : "Awaiting verification.")}</div>
            {r.excerpt === "" && <p>The reviewer returned no quotation.</p>}
            {r.reviewer_reason && r.reviewer_reason !== r.reasoning && <p>{r.reviewer_reason}</p>}
          </div>
          <div><strong>Source passage</strong>
            <p className={s.meta}>{String(data.citation.locator ?? "")}</p>
            <div className={s.quote} tabIndex={0}><Passage text={data.passage} excerpt={r.excerpt} /></div>
          </div>
        </div>}
      <h3>Versions and score adjustments</h3>
      {data.versions.map(row => <div className={s.event} key={row.version}>
        <button disabled={busy || row.version === data.version} onClick={() => {
          setVersion(row.version); setData(undefined); setNotice(""); setTarget("");
        }}>Version {row.version}</button>
        <div>{row.topic} · {row.decision ? label[row.decision] : "No review"} · {row.adjustments} adjusted {row.adjustments === 1 ? "quiz" : "quizzes"}
          <div className={s.meta}>Saved {date(row.captured_at)} {row.invalid_reason && " · " + row.invalid_reason}
            {row.invalidated_at && " · " + date(row.invalidated_at)}</div>
        </div>
      </div>)}
      {current && <>
        <h3>Automated review</h3>
        {recent && <p role="status">{label[recent.action]} · {label[recent.state]} · {date(recent.updated_at)}</p>}
        {active ? <p>{recent.state === "running" ? "Your Mac is processing this request." :
            data.worker_recent ? "The Mac worker checked in recently." : "Open Start Review Worker.command on your Mac to process this request."}
            {" "}This page updates automatically.</p>
          : !data.actions.length ? <p>Automated review is unavailable for this revision.</p>
          : <>
            <p className={s.meta}>Requests run on your Mac. Human verification takes precedence.</p>
            <div className={s.row}>
              {data.actions.includes("verify") && <button disabled={busy} className={s.primary} onClick={() => submit("verify")}>Queue verification</button>}
              {data.actions.includes("correct") && <button disabled={busy} onClick={() => submit("correct")}>Request correction</button>}
            </div>
            {data.actions.includes("categorize") && <div className={s.row}>
              <select aria-label="New topic" value={target} onChange={e => setTarget(e.target.value)}>
                <option value="">Choose a different topic</option>
                {topics.filter(t => t.id !== data.topic_id).map(t => <option key={t.id} value={t.id}>{t.name}</option>)}
              </select>
              <button disabled={busy || !target} onClick={() => submit("categorize")}>Change topic</button>
            </div>}
          </>}
        {data.requests.length > 1 && <details><summary>Request history</summary>
          {data.requests.map((item,i) => <p key={i}>Version {item.version} · {label[item.action]} · {label[item.state]} · {date(item.updated_at)}</p>)}
        </details>}
      </>}
    </>}
  </>;
}

export function ReviewCenter({ filter, onChange }: { filter?: { topic: string; id?: string }; onChange: () => void }) {
  const [available, setAvailable] = useState(false);
  const [state, setState] = useState("held");
  const [topic, setTopic] = useState("");
  const [search, setSearch] = useState("");
  const [topics, setTopics] = useState<TaxonomyCategory[]>([]);
  const [offset, setOffset] = useState(0);
  const [selected, setSelected] = useState("");
  const [page, setPage] = useState<{ items: ReviewItem[]; total: number; worker_recent?: boolean }>();
  const [failed, setFailed] = useState(false);
  const [reload, setReload] = useState(0);
  const top = useRef<HTMLElement>(null);

  useEffect(() => {
    api.listCategories().then(rows => setTopics(rows.filter(t => t.parent_id).sort((a,b) => a.name.localeCompare(b.name))))
      .catch(() => setFailed(true));
  }, []);
  useEffect(() => {
    if (!filter || (!filter.id && !topics.length)) return;
    setAvailable(false); setState(filter.id ? "flagged" : "held"); setSelected(filter.id ?? ""); setSearch(""); setOffset(0);
    setTopic(topics.find(t => t.name === filter.topic)?.id ?? "");
    top.current?.scrollIntoView?.({ block: "start" });
  }, [filter, topics]);
  useEffect(() => {
    if (selected) return;
    let live = true;
    setPage(undefined); setFailed(false);
    const timer = setTimeout(() => {
      api.reviews(state, topic, search, offset, available).then(result => { if (live) setPage(result); })
        .catch(() => { if (live) setFailed(true); });
    }, 200);
    return () => { live = false; clearTimeout(timer); };
  }, [state, topic, search, offset, selected, reload, available]);

  return <section className={s.center} ref={top} aria-label="Question Review Center">
    <h1>Question Review Center</h1>
    {selected ? <Inspector id={selected} topics={topics} onChange={onChange} close={() => setSelected("")} /> : <>
      <div className={s.row}>
        {["drafts","flagged","replace","rewrite","check","routine","human","deleted","held","pending","passed","requests","all"].map(key =>
          <button key={key} aria-pressed={state === key} onClick={() => { setState(key); setOffset(0); if (["flagged","deleted","held"].includes(key)) setAvailable(false); }}>{label[key]}</button>)}
      </div>
      <p className={s.meta}>Exam fit suggestions screen for course content, repeated stems and writing problems. They do not establish clinical accuracy.</p>
      <details><summary>Review standards</summary>
        <p>Check scope against the <a style={{color:"#00e5ff"}} href="https://nccaa.org/handbooks/certification-exam/" target="_blank" rel="noreferrer">NCCAA exam outline</a>.
        Use the <a style={{color:"#00e5ff"}} href="https://www.theaba.org/wp-content/uploads/2022/12/BASIC_Questions.pdf" target="_blank" rel="noreferrer">ABA sample</a> for style only.</p>
        <p>Test an entry-level concept or decision. Provide needed findings and plausible alternatives. Confirm the key and explanation against the cited page. Replace questions about instructors, course logistics and reading assignments.</p>
      </details>
      <div className={s.row}>
        <button aria-pressed={available} onClick={() => {setAvailable(!available); setOffset(0);}}>Available in quizzes only</button>
        <input type="search" aria-label="Find question" placeholder="Search question text or ID" value={search}
          onChange={e => { setSearch(e.target.value); setOffset(0); }} />
        <select aria-label="Filter by topic" value={topic} onChange={e => { setTopic(e.target.value); setOffset(0); }}>
          <option value="">All topics</option>
          {topics.map(t => <option key={t.id} value={t.id}>{t.name}</option>)}
        </select>
        <button onClick={() => { setReload(n => n + 1); onChange(); }}>Refresh</button>
      </div>
      {page && <p className={s.meta}>{page.worker_recent ? "Mac worker checked in within the last two minutes." :
        "Mac worker hasn’t checked in recently. Requests will wait in the queue."}</p>}
      {failed ? <p role="alert">Couldn’t load the review center. Check your admin access and refresh.</p>
        : !page ? <p role="status">Loading questions…</p>
        : !page.items.length ? <p>No matching questions.</p>
        : <>
          <p className={s.meta}>{offset + 1}–{offset + page.items.length} of {page.total}</p>
          {page.items.map(item => <button key={item.id} className={s.item} onClick={() => {setSelected(item.id); top.current?.scrollIntoView?.();}}>
            <span className={s.badge} data-state={item.review_state}>{label[item.review_state]}</span>
            <span className={s.meta}>{item.topic} · v{item.version} {item.status === "excluded" && " · Excluded"}
              {item.request && " · " + label[item.request]}</span>
            <strong>{state === "drafts" ? item.draft_stem : item.stem}</strong>
            {item.draft_stem && <span className={s.meta}>{state === "drafts" ? "Replaces · " + item.stem : "Replacement draft available"}</span>}
            {item.reasons?.[0] && <span className={s.meta}>{item.reasons[0]}</span>}
          </button>)}
        </>}
      <div className={s.row}>
        {offset > 0 && <button onClick={() => setOffset(offset - 20)}>Previous</button>}
        {page && offset + 20 < page.total && <button onClick={() => setOffset(offset + 20)}>Next</button>}
      </div>
    </>}
  </section>;
}
