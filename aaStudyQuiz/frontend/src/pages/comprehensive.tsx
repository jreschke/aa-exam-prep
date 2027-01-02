import { useRouter } from "next/router";
import { useState } from "react";

import { AppShell } from "@/components/AppShell";
import { RequireAuth } from "@/components/RequireAuth";
import { api } from "@/lib/apiClient";
import { setQuizSession } from "@/lib/session";
import { colors, fonts, radii } from "@/lib/theme";

const inputStyle = {
  background: colors.surface,
  border: `1px solid ${colors.border}`,
  borderRadius: radii.sm,
  color: colors.text,
  fontFamily: fonts.body,
  padding: "8px 12px",
  width: 100,
};

const primaryButtonStyle = {
  background: colors.cyan,
  border: "none",
  borderRadius: radii.sm,
  color: colors.bg,
  cursor: "pointer",
  fontFamily: fonts.body,
  fontWeight: 600,
  marginTop: 16,
  padding: "12px 20px",
};

function ComprehensiveStart() {
  const router = useRouter();
  const [questionCount, setQuestionCount] = useState(20);
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function startQuiz() {
    setStarting(true);
    setError(null);
    try {
      const session = await api.startComprehensiveSession(questionCount);
      setQuizSession({
        sessionId: session.session_id,
        mode: session.mode,
        notice: session.total_questions < questionCount
          ? `Only ${session.total_questions} of ${questionCount} questions were available with your current settings.`
          : undefined,
        totalQuestions: session.total_questions,
        answeredCount: 0,
        currentQuestion: session.first_question,
        sessionComplete: false,
      });
      router.push(`/quiz/${session.session_id}`);
    } catch (err) {
      setError((err as Error).message);
      setStarting(false);
    }
  }

  return (
    <>
      <h1 style={{ fontFamily: fonts.heading, fontSize: 24, marginBottom: 12 }}>Comprehensive quiz</h1>
      <p style={{ color: colors.textMuted, marginBottom: 20, maxWidth: 560 }}>
        Samples across every sub-category, weighted by your mastery history - unmastered categories show up more
        often, mastered ones less (or not at all, per your retention setting on the stats page).
      </p>
      <label style={{ display: "block", marginBottom: 16 }}>
        <div style={{ color: colors.textMuted, fontSize: 13, marginBottom: 6 }}>Number of questions</div>
        <input
          type="number"
          min={1}
          max={200}
          value={questionCount}
          onChange={(e) => setQuestionCount(Number(e.target.value))}
          style={inputStyle}
        />
      </label>
      {error && (
        <p role="alert" style={{ color: colors.red }}>
          {error.includes("All topics excluded") ? <>All topics are excluded. <a href={router.basePath + "/stats"}>Change retention in Stats</a> or choose a category.</> : error}
        </p>
      )}
      <button onClick={startQuiz} disabled={starting || questionCount < 1} style={primaryButtonStyle}>
        {starting ? "Starting..." : "Start quiz"}
      </button>
    </>
  );
}

export default function ComprehensivePage() {
  return (
    <RequireAuth>
      <AppShell active="categories">
        <ComprehensiveStart />
      </AppShell>
    </RequireAuth>
  );
}
