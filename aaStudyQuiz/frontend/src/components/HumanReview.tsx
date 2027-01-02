import { useState } from "react";
import { api, type ManualDecision, type ReviewDetail, type TaxonomyCategory } from "@/lib/apiClient";
import s from "./ReviewCenter.module.css";

export function HumanReview({ data, topics, saved, busy, lock, draftId }: {
  draftId?: string; data: ReviewDetail; topics: TaxonomyCategory[]; saved: (message: string) => void;
  busy: boolean; lock: (busy: boolean) => void;
}) {
  const [mode, setMode] = useState<ManualDecision["action"] | undefined>(draftId ? "human" : undefined);
  const [reason, setReason] = useState(draftId ? "Replaced course content after reviewing the cited page." : "");
  const [stem, setStem] = useState(data.stem);
  const [topic, setTopic] = useState(data.topic_id);
  const [choices, setChoices] = useState(data.options.map(o => o.text));
  const [correct, setCorrect] = useState(data.options.findIndex(o => o.is_correct));
  const [explanation, setExplanation] = useState(data.explanation);
  const original = data.notes?.find(n => n.action === "human")?.source_text ?? data.passage ?? "";
  const [source, setSource] = useState(original);
  const [invalidate, setInvalidate] = useState(false);
  const [error, setError] = useState("");
  const invalid = data.versions.find(v => v.version === data.version)?.invalid_reason;
  const editing = mode === "human";
  const deleting = mode === "deleted";
  const choose = (action?: ManualDecision["action"]) => {
    if (!action) {
      setStem(data.stem); setTopic(data.topic_id); setChoices(data.options.map(o => o.text));
      setCorrect(data.options.findIndex(o => o.is_correct)); setSource(original); setExplanation(data.explanation);
    }
    setMode(action); setReason(""); setError(""); setInvalidate(false);
  };
  async function save() {
    if (!mode || busy) return;
    const body: ManualDecision = { action: mode, version: data.version, reason: reason.trim(), invalidate };
    if (draftId) body.draft_id = draftId;
    if (editing) {
      if (new Set(choices.map(c => c.trim().toLowerCase())).size !== choices.length ||
        choices.some(c => !c.trim()) || !stem.trim() || !explanation.trim() || correct < 0 ||
        (source !== original && !source.trim())) {
        setError("Complete the question, choose one key and make each answer distinct. Source edits cannot be blank.");
        return;
      }
      Object.assign(body, { stem, choices, correct, explanation, topic_id: topic });
      if (data.access && source !== original) body.source_text = source;
    }
    const message = draftId ? "Approve this replacement with the displayed reference? The original will remain in version history." : deleting ? "Delete this question from quizzes and archive its history?" : editing ?
      "Confirm you checked the question, answer and evidence. Your decision supersedes the AI review." :
      "Flag this question and keep it out of new quizzes?";
    if (!window.confirm(message + (invalidate ? " This will also remove this revision from previous scores." : ""))) return;
    lock(true); setError("");
    try {
      const result = await api.manualReview(data.id, body);
      saved(draftId ? "Replacement approved." + (result.status === "excluded" ? " An exclusion still applies." : "") : deleting ? "Question deleted. Its history is preserved." : editing ?
        "Human verification saved." + (result.status === "excluded" ? " An independent exclusion still applies." : "") :
        "Flagged and hidden from new quizzes.");
    } catch (e) {
      setError(String(e).includes("409") ? "The question changed or has a dispute. Refresh before saving." :
        "Couldn’t save. Check your entries and access, then try again.");
    } finally { lock(false); }
  }

  return <div className={s.manual}>
    <strong>Human review</strong>
    {data.disputed && <p>Resolve the open dispute below before editing or deleting.</p>}
    {data.other_hold && <p>Verification will keep this question excluded. Check its original restriction.</p>}
    {!mode ? <div className={s.row}>
      <button className={s.primary} disabled={busy || data.disputed} onClick={() => choose("human")}>Edit &amp; verify</button>
      <button disabled={busy} onClick={() => choose("flag")}>Flag &amp; hide</button>
      <button className={s.danger} disabled={busy || data.disputed} onClick={() => choose("deleted")}>Delete question</button>
    </div> : <form onSubmit={e => {e.preventDefault(); void save();}}>
      {editing && <>
        <p>Check one CAA objective, a self-contained stem, one best answer and plausible alternatives. Keep course details in the reference.</p>
        <label>Question<textarea required maxLength={6000} rows={4} value={stem} onChange={e => setStem(e.target.value)} /></label>
        <fieldset><legend>Select the correct answer</legend>
          {choices.map((c,i) => <div key={i} className={s.choice}>
            <label><input type="radio" name={draftId ?? "correct"} checked={correct === i} onChange={() => setCorrect(i)} /> {data.options[i].id.toUpperCase()}</label>
            <textarea aria-label={"Choice " + (i+1)} maxLength={3000} required rows={2} value={c}
              onChange={e => setChoices(choices.map((v,j) => i === j ? e.target.value : v))} />
          </div>)}
        </fieldset>
        <label>Explanation<textarea required maxLength={10000} rows={4} value={explanation} onChange={e => setExplanation(e.target.value)} /></label>
        <label>Question topic<select value={topic} onChange={e => setTopic(e.target.value)}>
          {!topics.some(t => t.id === topic) && <option value={topic}>Current topic</option>}
          {topics.map(t => <option key={t.id} value={t.id}>{t.name}</option>)}
        </select></label>
        {data.access && <label>Source text for this question
          <textarea rows={6} maxLength={30000} value={source} onChange={e => setSource(e.target.value)} />
          <span className={s.meta}>Only approved admins see this correction. The original file, page and other questions stay unchanged.</span>
        </label>}
      </>}
      <label>{deleting ? "Reason for deletion" : editing ? "Verification or correction notes" : "Reason for flagging"}
        <textarea rows={2} required maxLength={1500} value={reason} onChange={e => setReason(e.target.value)} />
      </label>
      {mode !== "flag" && !invalid && <label><input type="checkbox" checked={invalidate}
        onChange={e => setInvalidate(e.target.checked)} /> Version {data.version} was invalid. Remove it from past scores.</label>}
      {error && <p role="alert">{error}</p>}
      <div className={s.row}>
        <button disabled={busy || !reason.trim() || (!!draftId && data.disputed)} className={deleting ? s.danger : s.primary}>
          {draftId ? "Approve replacement" : editing ? "Save as human verified" : deleting ? "Confirm deletion" : "Save flag and hide"}</button>
        {!draftId && <button type="button" disabled={busy} onClick={() => choose()}>Cancel</button>}
      </div>
    </form>}
  </div>;
}
