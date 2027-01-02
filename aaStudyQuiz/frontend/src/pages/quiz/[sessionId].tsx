import { SourceReference } from "@/components/SourceReference";
import { useRouter } from "next/router";
import { useState, useEffect } from "react";
import Link from "next/link";

import { AppShell } from "@/components/AppShell";
import { RequireAuth } from "@/components/RequireAuth";
import { DisputeForm } from "@/components/DisputeForm";
import { RatingForm } from "@/components/RatingForm";
import { api, type AnswerResult } from "@/lib/apiClient";
import { setQuizSession, updateQuizSession, useQuizSession } from "@/lib/session";
import { colors, fonts, radii } from "@/lib/theme";

const cardStyle = {
  background: colors.card,
  border: `1px solid ${colors.border}`,
  borderRadius: radii.lg,
  padding: 20,
};

const optionLabelStyle = {
  alignItems: "center" as const,
  background: colors.surface,
  border: `1px solid ${colors.border}`,
  borderRadius: radii.sm,
  cursor: "pointer",
  display: "flex",
  gap: 10,
  marginBottom: 8,
  padding: "12px 14px",
};

function optionStyle(optionId: string, selectedOption: string | null, result: AnswerResult | null) {
  if (!result || result.skipped) return optionLabelStyle;

  if (optionId === result.correct_option_id) {
    return { ...optionLabelStyle, background: "rgba(0,230,118,0.12)", border: `1px solid ${colors.green}` };
  }
  if (optionId === selectedOption) {
    return { ...optionLabelStyle, background: "rgba(255,23,68,0.12)", border: `1px solid ${colors.red}` };
  }
  return optionLabelStyle;
}

const primaryButtonStyle = {
  background: colors.cyan,
  border: "none",
  borderRadius: radii.sm,
  color: colors.bg,
  cursor: "pointer",
  fontFamily: fonts.body,
  fontWeight: 600,
  marginTop: 12,
  padding: "12px 20px",
};

const secondaryButtonStyle = {
  background: "transparent",
  border: `1px solid ${colors.border}`,
  borderRadius: radii.sm,
  color: colors.text,
  cursor: "pointer",
  fontFamily: fonts.body,
  marginTop: 12,
  padding: "10px 16px",
};

function QuizTaking() {
  const router = useRouter();
  const sessionId = router.query.sessionId as string;
  const session = useQuizSession();

  const [selectedOption, setSelectedOption] = useState<string | null>(session?.feedback?.selected ?? null);
  const [result, setResult] = useState<AnswerResult | null>(session?.feedback?.result ?? null);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [showDispute, setShowDispute] = useState(false);

  const [unavailable, setUnavailable] = useState(false);
  useEffect(() => {
    if (!sessionId || session?.sessionId === sessionId) return;
    let active = true;
    let advanced: string | null;
    try {
      if (sessionStorage.getItem("activeQuiz") !== sessionId) {
        setUnavailable(true);
        return;
      }
      advanced = sessionStorage.getItem("advancedQuiz");
    } catch { setUnavailable(true); return; }
    api.resumeSession(sessionId).then(saved => {
      if (!active) return;
      const feedback = saved.feedback;
      if (feedback && advanced !== sessionId + "/" + feedback.question.id) {
        setSelectedOption(feedback.selected);
        setResult(feedback.result);
        setQuizSession({ ...saved, currentQuestion: feedback.question, sessionComplete: false,
          answeredCount: saved.answeredCount - (feedback.result.skipped && !feedback.counted ? 0 : 1) });
      } else setQuizSession({ ...saved, feedback: null });
    }).catch(() => { if (active) setUnavailable(true); });
    return () => { active = false; };
  }, [sessionId, session?.sessionId]);

  async function exitQuiz() {
    await api.exitSession(sessionId).catch(() => undefined);
    setQuizSession(null);
    router.push("/categories");
  }

  if (!session || session.sessionId !== sessionId) {
    if (!unavailable) return <p role="status">Restoring quiz…</p>;
    return <>
      <p>Couldn’t restore this quiz. Saved answers are in Stats.</p>
      <Link href="/categories" style={{ color: colors.cyan }}>Start a new quiz</Link>
    </>;
  }

  const question = session.currentQuestion;

  async function submitAnswer() {
    if (!selectedOption || !question) return;
    setSubmitting(true);
    setError(null);
    try {
      const answerResult = await api.submitAnswer(sessionId, question.id, selectedOption);
      setResult(answerResult);
      updateQuizSession({ feedback: { question, selected: selectedOption, result: answerResult } });
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSubmitting(false);
    }
  }

  function goToNext() {
    if (!result) return;
    try { sessionStorage.setItem("advancedQuiz", sessionId + "/" + question!.id); } catch {}
    updateQuizSession({
      feedback: null,
      currentQuestion: result.next_question,
      answeredCount: session!.answeredCount + (result.skipped && !session!.feedback?.counted ? 0 : 1),
      totalQuestions: result.total_questions ?? session!.totalQuestions,
      sessionComplete: result.session_complete,
    });
    setResult(null);
    setSelectedOption(null);
    setShowDispute(false);
  }

  if (session.sessionComplete || (!question && !result)) {
    return (
      <>
        <h1 style={{ fontFamily: fonts.heading, fontSize: 24 }}>Quiz complete</h1>
        {session.notice && <p role="status">{session.notice}</p>}
        <Link href="/stats" style={{ color: colors.cyan }}>Review answers in Stats</Link>
        <p style={{ color: colors.textMuted, marginBottom: 16 }}>
          You answered {session.answeredCount} of {session.totalQuestions} questions.
        </p>
        <Link href="/categories" style={{ color: colors.cyan }}>
          Study another category
        </Link>
      </>
    );
  }

  if (!question) {
    return <p style={{ color: colors.textMuted }}>Loading question...</p>;
  }

  return (
    <div style={cardStyle}>
      <button style={{ ...secondaryButtonStyle, float: "right", marginTop: 0 }} onClick={exitQuiz} disabled={submitting}>Exit quiz</button>
      {session.notice && <p role="status">{session.notice}</p>}
      <p style={{ color: colors.textMuted, fontSize: 13 }}>
        Question {session.answeredCount + 1} of {session.totalQuestions}
      </p>
      {question.status === "warned" && (
        <p role="status" style={{ color: colors.textMuted, fontSize: 13 }}>
          ⚠ AI-generated — verify against source
        </p>
      )}

      <h2 style={{ fontFamily: fonts.heading, fontSize: 18, marginBottom: 16 }}>{question.stem}</h2>

      <fieldset disabled={submitting || result !== null} style={{ border: "none", margin: 0, padding: 0 }}>
        {question.options.map((option) => (
          <label key={option.id} style={optionStyle(option.id, selectedOption, result)}>
            <input
              type="radio"
              name="answer"
              value={option.id}
              checked={selectedOption === option.id}
              onChange={() => setSelectedOption(option.id)}
            />
            {option.text}
          </label>
        ))}
      </fieldset>

      {error && (
        <p role="alert" style={{ color: colors.red }}>
          {error}
        </p>
      )}

      {!result && (
        <button onClick={submitAnswer} disabled={!selectedOption || submitting} style={primaryButtonStyle}>
          {submitting ? "Submitting..." : "Submit answer"}
        </button>
      )}

      {result && (
        <section style={{ borderTop: `1px solid ${colors.border}`, marginTop: 16, paddingTop: 16 }}>
          {result.total_questions !== undefined && result.total_questions < session.totalQuestions && (
            <p role="status">Some questions became unavailable. This quiz now has {result.total_questions} questions.</p>
          )}
          {result.skipped ? (
            <p role="status">This question changed or was withdrawn. Your answer won’t count toward your score.</p>
          ) : (
            <>
              <p style={{ color: result.is_correct ? colors.green : colors.red, fontWeight: 600 }}>
                {result.is_correct ? "Correct!" : "Incorrect."}
              </p>
              {!result.is_correct && (
                <p>
                  Correct answer:{" "}
                  {question.options.find((o) => o.id === result.correct_option_id)?.text ?? result.correct_option_id}
                </p>
              )}
              <p style={{ color: colors.textMuted }}>{result.explanation}</p>
              <SourceReference citation={result.citation} warned={result.status === "warned"} />

              <RatingForm questionId={question.id} />

              {!showDispute ? (
                <button onClick={() => setShowDispute(true)} style={secondaryButtonStyle}>
                  Dispute this item
                </button>
              ) : (
                <DisputeForm attemptId={sessionId} questionId={question.id} />
              )}
            </>
          )}
          <div>
            <button onClick={goToNext} style={primaryButtonStyle}>
              {result.session_complete ? "Finish" : "Next question"}
            </button>
          </div>
        </section>
      )}
    </div>
  );
}

export default function QuizSessionPage() {
  return (
    <RequireAuth>
      <AppShell active="categories">
        <QuizTaking />
      </AppShell>
    </RequireAuth>
  );
}
