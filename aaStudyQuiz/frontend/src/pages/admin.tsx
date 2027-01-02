import { ReviewCenter } from "@/components/ReviewCenter";
import { PresentationAccess } from "@/components/PresentationAccess";
import { useEffect, useState, type CSSProperties } from "react";

import { AppShell } from "@/components/AppShell";
import { RequireAuth } from "@/components/RequireAuth";
import {
  api,
  type DisputeResolution,
  type FlaggedQuestion,
  type OpenDispute,
  type ReviewQuestion,
  type ReviewCoverage,
} from "@/lib/apiClient";
import { colors, fonts, radii } from "@/lib/theme";

const cardStyle: CSSProperties = {
  background: colors.card,
  border: `1px solid ${colors.border}`,
  borderRadius: radii.lg,
  marginBottom: 16,
  padding: 16,
};

function buttonStyle(disabled: boolean): CSSProperties {
  return {
    background: "transparent",
    border: `1px solid ${colors.border}`,
    borderRadius: radii.sm,
    color: colors.text,
    cursor: disabled ? "not-allowed" : "pointer",
    fontFamily: fonts.body,
    marginRight: 8,
    marginTop: 8,
    // Without this a disabled button looks clickable, and clicking it seems to do nothing.
    opacity: disabled ? 0.45 : 1,
    padding: "8px 14px",
  };
}

const noticeStyle: CSSProperties = { color: colors.green, fontWeight: 600, marginTop: 8 };

const inputStyle: CSSProperties = {
  background: colors.surface,
  border: `1px solid ${colors.border}`,
  borderRadius: radii.sm,
  color: colors.text,
  display: "block",
  fontFamily: fonts.body,
  marginTop: 4,
  padding: 8,
  width: "100%",
};

const COMPONENTS = [
  { value: "question_direct_edit", label: "The question itself" },
  { value: "prompt", label: "The generation prompt" },
  { value: "retrieval_index", label: "Source search" },
  { value: "knowledge_base", label: "The source material" },
] as const;

function QuestionDetails({ question }: { question: ReviewQuestion }) {
  return (
    <>
      <p style={{ fontWeight: 600 }}>{question.stem}</p>
      <ul style={{ margin: "8px 0", paddingLeft: 20 }}>
        {question.options.map((option) => (
          <li key={option.id} style={{ color: option.is_correct ? colors.green : colors.text }}>
            {option.text}
            {option.is_correct && " (marked correct)"}
          </li>
        ))}
      </ul>
      <p style={{ color: colors.textMuted, fontSize: 14 }}>{question.explanation}</p>
      <p style={{ color: colors.textMuted, fontSize: 13 }}>Source: {String(question.citation.locator ?? "")}</p>
    </>
  );
}

function DisputeCard({ dispute, onResolved }: { dispute: OpenDispute; onResolved: () => void }) {
  const [component, setComponent] = useState<(typeof COMPONENTS)[number]["value"]>("question_direct_edit");
  const [description, setDescription] = useState("");
  const [hideQuestion, setHideQuestion] = useState(true);
  const [notes, setNotes] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function resolve(resolution: DisputeResolution) {
    setSaving(true);
    setError(null);
    try {
      await api.resolveDispute(dispute.id, resolution);
      onResolved();
    } catch (err) {
      setError((err as Error).message);
      setSaving(false);
    }
  }

  return (
    <div style={cardStyle}>
      <QuestionDetails question={dispute.question} />
      <p>
        <strong>Reported problem:</strong> {dispute.claimed_error}
      </p>
      <p>
        <strong>Their source:</strong> {dispute.user_source}
      </p>

      <label style={{ display: "block", marginTop: 12 }}>
        What needs to change
        <select value={component} onChange={(e) => setComponent(e.target.value as typeof component)} style={inputStyle}>
          {COMPONENTS.map((c) => (
            <option key={c.value} value={c.value}>
              {c.label}
            </option>
          ))}
        </select>
      </label>
      <label style={{ display: "block", marginTop: 8 }}>
        What you found (required to accept)
        <textarea value={description} onChange={(e) => setDescription(e.target.value)} style={inputStyle} />
      </label>
      <label style={{ alignItems: "center", display: "flex", gap: 8, marginTop: 8 }}>
        <input type="checkbox" checked={hideQuestion} onChange={(e) => setHideQuestion(e.target.checked)} />
        Hide this question from quizzes
      </label>
      <button
        disabled={saving || !description.trim()}
        onClick={() =>
          resolve({ outcome: "validated", changed_component: component, description, exclude_question: hideQuestion })
        }
        style={buttonStyle(saving || !description.trim())}
      >
        {saving ? "Saving..." : "Accept dispute"}
      </button>
      {!description.trim() && (
        <span style={{ color: colors.textMuted, fontSize: 13 }}>Fill in &quot;What you found&quot; to accept.</span>
      )}

      <label style={{ display: "block", marginTop: 16 }}>
        Why it&apos;s not a problem (optional)
        <textarea value={notes} onChange={(e) => setNotes(e.target.value)} style={inputStyle} />
      </label>
      <button
        disabled={saving}
        onClick={() => resolve({ outcome: "rejected", resolution_notes: notes })}
        style={buttonStyle(saving)}
      >
        Reject dispute
      </button>
      {error && (
        <p role="alert" style={{ color: colors.red }}>
          {error}
        </p>
      )}
    </div>
  );
}

function FlaggedCard({ flagged, onChanged, inspect }: { inspect?: (id: string) => void; flagged: FlaggedQuestion; onChanged: (q: ReviewQuestion) => void }) {
  const { question } = flagged;
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const flags = [flagged.is_administrative && "administrative content", flagged.has_incorrect_answer && "incorrect answer"]
    .filter(Boolean)
    .join(", ");

  async function run(action: (id: string) => Promise<ReviewQuestion>, done: string) {
    setSaving(true);
    setError(null);
    setNotice(null);
    try {
      onChanged(await action(question.id));
      setNotice(done);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSaving(false);
    }
  }

  let status = "Live in quizzes";
  if (question.hidden_by_admin) status = "Hidden by you";
  else if (question.status === "excluded") status = "Excluded by a dispute or the citation check";

  return (
    <div style={cardStyle}>
      <QuestionDetails question={question} />
      <p style={{ fontSize: 13 }}>
        You flagged: {flags} · <strong>{status}</strong>
      </p>
      {inspect && <button style={buttonStyle(false)} onClick={() => inspect(question.id)}>Review and edit</button>}
      {question.hidden_by_admin && (
        <button
          disabled={saving}
          onClick={() => run(api.restoreQuestion, "Restored - students will see this question again.")}
          style={buttonStyle(saving)}
        >
          Restore to quizzes
        </button>
      )}
      {question.status !== "excluded" && (
        <button
          disabled={saving}
          onClick={() => run(api.hideQuestion, "Hidden - students won't see this question in new quizzes.")}
          style={buttonStyle(saving)}
        >
          Hide from quizzes
        </button>
      )}
      {notice && (
        <p role="status" style={noticeStyle}>
          {notice}
        </p>
      )}
      {error && (
        <p role="alert" style={{ color: colors.red }}>
          {error}
        </p>
      )}
    </div>
  );
}

export function AdminReview({ inspect }: { inspect?: (id:string) => void } = {}) {
  const [disputes, setDisputes] = useState<OpenDispute[] | null>(null);
  const [flagged, setFlagged] = useState<FlaggedQuestion[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([api.listOpenDisputes(), api.listFlaggedQuestions()])
      .then(([d, f]) => {
        setDisputes(d);
        setFlagged(f);
      })
      .catch((err: Error) => setError(err.message));
  }, []);

  if (error) {
    return (
      <p role="alert" style={{ color: colors.red }}>
        {error.startsWith("403") ? "This page is for admins only." : error}
      </p>
    );
  }
  if (!disputes || !flagged) return <p style={{ color: colors.textMuted }}>Loading...</p>;

  return (
    <>
      <h1 style={{ fontFamily: fonts.heading, fontSize: 24 }}>Open disputes ({disputes.length})</h1>
      {disputes.length === 0 && <p style={{ color: colors.textMuted }}>Nothing waiting for review.</p>}
      {disputes.map((dispute) => (
        <DisputeCard
          key={dispute.id}
          dispute={dispute}
          onResolved={() => setDisputes((prev) => (prev ?? []).filter((d) => d.id !== dispute.id))}
        />
      ))}

      <h1 style={{ fontFamily: fonts.heading, fontSize: 24, marginTop: 32 }}>Questions you flagged ({flagged.length})</h1>
      <p style={{ color: colors.textMuted, fontSize: 14 }}>
        Your &quot;administrative content&quot; and &quot;incorrect answer&quot; flags hide a question straight away.
        Flags from before this change may still be live.
      </p>
      {flagged.map((item) => (
        <FlaggedCard
          key={item.question.id}
          inspect={inspect} flagged={item}
          onChanged={(question) =>
            setFlagged((prev) => (prev ?? []).map((f) => (f.question.id === question.id ? { ...f, question } : f)))
          }
        />
      ))}
    </>
  );
}

const metrics = ["total", "available", "pending", "passed", "held", "corrected", "excluded"] as const;

function Coverage({ inspect }: { inspect: (topic: string) => void }) {
  const [rows, setRows] = useState<ReviewCoverage[] | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    api.reviewCoverage().then(setRows).catch(() => setFailed(true));
  }, []);
  if (failed) return <p role="alert">Couldn’t load question review counts.</p>;
  if (!rows) return <p role="status">Loading review counts…</p>;
  const sum = (metric: typeof metrics[number]) => rows.reduce((n, row) => n + row[metric], 0);
  return (
    <details style={{ ...cardStyle, marginBlock: 20 }}>
      <summary style={{ cursor: "pointer" }}>
        Topic coverage · {sum("available")} of {sum("total")} available · {sum("pending")} awaiting review
      </summary>
      <p>Pending includes existing questions still available with a warning. Passed includes human verification and automated approvals. Corrected and excluded counts can overlap review states.</p>
      <div style={{ overflowX: "auto" }}>
        <table style={{ width: "100%", borderSpacing: 10, textAlign: "right" }}>
          <thead><tr><th style={{ textAlign: "left" }}>Topic</th>
            {metrics.map(m => <th key={m} style={{ textTransform: "capitalize" }}>{m}</th>)}
          </tr></thead>
          <tbody>{rows.map(row => (
            <tr key={row.topic}>
              <th scope="row" style={{ textAlign: "left" }}>{row.topic}</th>
              {metrics.map(m => <td key={m}>{m === "held" && row.held ?
                <button style={{ ...buttonStyle(false), color: colors.cyan, margin: 0 }}
                  aria-label={`Inspect ${row.held} held in ${row.topic}`} onClick={() => inspect(row.topic)}>{row.held}</button>
                : row[m]}</td>)}
            </tr>
          ))}</tbody>
          <tfoot><tr><th scope="row" style={{ textAlign: "left" }}>All topics</th>
            {metrics.map(m => <td key={m}>{sum(m)}</td>)}
          </tr></tfoot>
        </table>
      </div>
    </details>
  );
}

export default function AdminPage() {
  const [filter, setFilter] = useState<{ topic: string; id?: string }>();
  const [revision, setRevision] = useState(0);
  return (
    <RequireAuth>
      <AppShell active="admin">
        <ReviewCenter filter={filter} onChange={() => setRevision(v => v + 1)} />
        <Coverage key={revision} inspect={topic => setFilter({ topic })} />
        <PresentationAccess />
        <AdminReview key={revision} inspect={id => setFilter({topic:"", id})} />
      </AppShell>
    </RequireAuth>
  );
}
