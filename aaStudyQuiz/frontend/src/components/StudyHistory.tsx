import { useEffect, useState } from "react";
import { api, type HistoryAttempt } from "@/lib/apiClient";
import { colors, radii } from "@/lib/theme";
import { SourceReference } from "./SourceReference";

export async function exportAttempts(userId: string) {
  const rows: HistoryAttempt[] = [];
  for (;;) {
    const page = await api.history(userId, rows.length, 100);
    rows.push(...page.items);
    if (!page.more) return rows;
  }
}

const date = (iso: string) => new Date(iso).toLocaleString();
const muted = { color: colors.textMuted, fontSize: 13 };
const button = { background: colors.card, color: colors.cyan, border: 0, padding: 10, cursor: "pointer" };

export function Attempt({ item }: { item: HistoryAttempt }) {
  const score = !item.completed_at ? "Incomplete" :
    item.total_questions ? `${item.correct_count}/${item.total_questions}` : "Unscored";
  return (
    <details style={{ background: colors.card, borderRadius: radii.sm, padding: 16, marginBottom: 10 }}>
      <summary style={{ cursor: "pointer" }}>
        <strong>{item.category_label}</strong> · {score}
        <div style={{ ...muted, marginTop: 6 }}>
          {date(item.completed_at ?? item.started_at!)}
          {!item.started_at && " · Originally recorded · Summary only"}
          {!item.completed_at && ` · ${item.answers.length} answered`}
        </div>
        {item.adjusted_at && <p style={{ color: colors.cyan, marginBottom: 0 }}>
          Adjusted {date(item.adjusted_at)} · Originally {item.original_correct}/{item.original_total}
        </p>}
      </summary>
      {!item.started_at && <p>Individual answers weren’t saved for this quiz.</p>}
      {item.answers.map(answer => (
        <article key={answer.position} style={{ borderTop: `1px solid ${colors.border}`, marginTop: 16, paddingTop: 12 }}>
          <div style={muted}>{answer.topic} · Version {answer.version} · {date(answer.answered_at)}</div>
          <p><strong>{answer.position}. {answer.stem}</strong></p>
          {answer.reason && <p style={{ color: colors.cyan }}>
            Removed from scoring · {answer.reason} · {date(answer.invalidated_at!)}
          </p>}
          <p>{answer.reason ? "Original result" : "Result"} · {answer.original_correct ? "Correct" : "Incorrect"}</p>
          <ol type="A">
            {answer.options.map(o => <li key={o.id} style={{ marginBottom: 6 }}>{o.text}
              {o.id === answer.selected && <strong> · Your choice</strong>}
              {o.is_correct && <strong> · {answer.reason ? "Original key (withdrawn)" : "Answer key"}</strong>}
            </li>)}
          </ol>
          <details open={!answer.reason}>
            <summary style={{ cursor: "pointer" }}>{answer.reason ? "Original explanation (withdrawn)" : "Explanation"}</summary>
            <p>{answer.explanation}</p>
          </details>
          <SourceReference citation={answer.citation} warned />
        </article>
      ))}
    </details>
  );
}

export function StudyHistory({ userId }: { userId: string }) {
  const [offset, setOffset] = useState(0);
  const [page, setPage] = useState<{ items: HistoryAttempt[]; more: boolean }>();
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let active = true;
    setPage(undefined);
    setFailed(false);
    api.history(userId, offset).then(data => { if (active) setPage(data); })
      .catch(() => { if (active) setFailed(true); });
    return () => { active = false; };
  }, [userId, offset]);
  return (
    <section aria-label="Quiz history">
      <h2>Quiz history</h2>
      {failed ? <p role="alert">Couldn’t load quiz history.</p> : !page ? <p>Loading history…</p> : <>
        {!page.items.length && <p>No saved quizzes yet.</p>}
        {page.items.map(item => <Attempt key={item.id} item={item} />)}
        {offset > 0 && <button style={button} onClick={() => setOffset(offset - 10)}>Newer quizzes</button>}
        {page.more && <button style={button} onClick={() => setOffset(offset + 10)}>Older quizzes</button>}
      </>}
    </section>
  );
}
