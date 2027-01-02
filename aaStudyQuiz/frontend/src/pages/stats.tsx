import { useEffect, useState } from "react";

import { StudyHistory, exportAttempts } from "@/components/StudyHistory";
import { setQuizSession } from "@/lib/session";
import { AppShell } from "@/components/AppShell";
import { RequireAuth } from "@/components/RequireAuth";
import { api, type MasteryRecordResponse, type TaxonomyCategory } from "@/lib/apiClient";
import { colors, fonts, radii } from "@/lib/theme";
import { useAuth } from "@/lib/useAuth";

function downloadJson(filename: string, data: unknown) {
  const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(url);
}

const cardStyle = {
  background: colors.card,
  border: `1px solid ${colors.border}`,
  borderRadius: radii.lg,
  padding: 16,
};

const buttonStyle = {
  background: "transparent",
  border: `1px solid ${colors.border}`,
  borderRadius: radii.sm,
  color: colors.text,
  cursor: "pointer",
  fontFamily: fonts.body,
  padding: "8px 14px",
};

function KpiCard({ label, value, color }: { label: string; value: string; color?: string }) {
  return (
    <div style={{ ...cardStyle, flex: "1 1 160px" }}>
      <div style={{ color: colors.textMuted, fontSize: 13, marginBottom: 4 }}>{label}</div>
      <div style={{ color: color ?? colors.text, fontFamily: fonts.heading, fontSize: 24, fontWeight: 700 }}>{value}</div>
    </div>
  );
}

function AccuracyBar({ percent }: { percent: number }) {
  const color = percent >= 70 ? colors.green : colors.red;
  return (
    <div style={{ alignItems: "center", display: "flex", gap: 8 }}>
      <div style={{ background: colors.border, borderRadius: radii.pill, flex: 1, height: 6, overflow: "hidden" }}>
        <div style={{ background: color, height: "100%", width: `${percent}%` }} />
      </div>
      <span style={{ color, fontSize: 13, fontWeight: 600, width: 36 }}>{percent}%</span>
    </div>
  );
}

function StatusPill({ status }: { status: string }) {
  const isMastered = status === "mastered";
  return (
    <span
      style={{
        background: isMastered ? "rgba(0,230,118,0.15)" : "rgba(139,155,180,0.15)",
        borderRadius: radii.pill,
        color: isMastered ? colors.green : colors.textMuted,
        fontSize: 12,
        fontWeight: 600,
        padding: "3px 10px",
      }}
    >
      {isMastered ? "Mastered" : "Unmastered"}
    </span>
  );
}

function StatsView() {
  const { user } = useAuth();
  const [reset, setReset] = useState(0);
  const [records, setRecords] = useState<MasteryRecordResponse[]>([]);
  const [categoryNames, setCategoryNames] = useState<Record<string, string>>({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  async function reload() {
    if (!user) return;
    setLoading(true);
    setError(null);
    try {
      const [mastery, categories] = await Promise.all([api.getMastery(user.id), api.listCategories()]);
      setRecords(mastery);
      setCategoryNames(Object.fromEntries(categories.map((c: TaxonomyCategory) => [c.id, c.name])));
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    reload();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [user]);

  async function toggleRetention(record: MasteryRecordResponse) {
    if (!user) return;
    const next = record.retention_preference === "reduced_rate" ? "excluded" : "reduced_rate";
    try {
      const updated = await api.setRetentionPreference(user.id, record.sub_category_id, next);
      setRecords((prev) => prev.map((r) => (r.id === updated.id ? updated : r)));
    } catch (err) {
      setError((err as Error).message);
    }
  }

  async function handleReset() {
    if (!user) return;
    if (!window.confirm("Delete all saved answers, quiz history, active sessions and mastery stats? This can't be undone.")) return;
    try {
      await api.resetMastery(user.id);
      setRecords([]);
      setQuizSession(null);
      setReset(n => n + 1);
    } catch (err) {
      setError((err as Error).message);
    }
  }

  async function handleExport() {
    if (!user) return;
    try {
      const [quizAttempts, mastery] = await Promise.all([exportAttempts(user.id), api.getMastery(user.id)]);
      downloadJson("my-study-stats.json", { mastery, quiz_attempts: quizAttempts });
    } catch (err) {
      setError((err as Error).message);
    }
  }

  if (loading) return <p>Loading stats...</p>;

  const masteredCount = records.filter((r) => r.mastery_status === "mastered").length;
  const totalAttempts = records.reduce((sum, r) => sum + r.attempts, 0);
  const totalCorrect = records.reduce((sum, r) => sum + r.correct_count, 0);
  const avgAccuracy = totalAttempts > 0 ? Math.round((totalCorrect / totalAttempts) * 100) : 0;

  return (
    <>
      <div style={{ alignItems: "center", display: "flex", justifyContent: "space-between", flexWrap: "wrap", gap: 12, marginBottom: 20 }}>
        <h1 style={{ fontFamily: fonts.heading, fontSize: 24, margin: 0 }}>My stats</h1>
        <div style={{ display: "flex", gap: 8 }}>
          <button onClick={handleExport} style={buttonStyle}>
            Export
          </button>
          <button onClick={handleReset} style={buttonStyle}>
            Reset all stats
          </button>
        </div>
      </div>

      {error && (
        <p role="alert" style={{ color: colors.red }}>
          {error}
        </p>
      )}

      {user && <StudyHistory key={user.id + reset} userId={user.id} />}
      <h2>Topic progress</h2>
      {records.length === 0 ? (
        <p style={{ color: colors.textMuted }}>Answer a question to start tracking progress.</p>
      ) : (
        <>
          <div style={{ display: "flex", flexWrap: "wrap", gap: 12, marginBottom: 24 }}>
            <KpiCard label="Mastered" value={`${masteredCount}/${records.length}`} />
            <KpiCard label="Avg accuracy" value={totalAttempts ? `${avgAccuracy}%` : "Unscored"} color={avgAccuracy >= 70 ? colors.green : colors.red} />
            <KpiCard label="Total attempts" value={String(totalAttempts)} />
          </div>

          <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
            {records.map((record) => {
              const pct = record.attempts > 0 ? Math.round((record.correct_count / record.attempts) * 100) : 0;
              return (
                <div key={record.id} style={cardStyle}>
                  <div style={{ alignItems: "center", display: "flex", justifyContent: "space-between", marginBottom: 8 }}>
                    <span style={{ fontWeight: 600 }}>{categoryNames[record.sub_category_id] ?? record.sub_category_id}</span>
                    <StatusPill status={record.mastery_status} />
                  </div>
                  {record.attempts ? <AccuracyBar percent={pct} /> : <span>Unscored</span>}
                  <div style={{ color: colors.textMuted, fontSize: 13, margin: "8px 0" }}>
                    {record.attempts} attempts · {record.correct_count} correct · {record.consecutive_full_passes} consecutive
                    full passes
                  </div>
                  <button onClick={() => toggleRetention(record)} style={buttonStyle}>
                    {record.retention_preference === "reduced_rate" ? "Less often (1/4 rate)" : "Excluded"}
                  </button>
                </div>
              );
            })}
          </div>
        </>
      )}
    </>
  );
}

export default function StatsPage() {
  return (
    <RequireAuth>
      <AppShell active="stats">
        <StatsView />
      </AppShell>
    </RequireAuth>
  );
}
