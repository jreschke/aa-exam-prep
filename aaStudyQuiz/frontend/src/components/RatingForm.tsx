import { useState, type FormEvent } from "react";

import { api, type RatingResponse } from "@/lib/apiClient";
import { colors, fonts, radii } from "@/lib/theme";

interface RatingFormProps {
  questionId: string;
  onSubmitted?: (rating: RatingResponse) => void;
}

/** Optional, lightweight quality flags - not the full dispute flow (see DisputeForm). */
export function RatingForm({ questionId, onSubmitted }: RatingFormProps) {
  const [isAdministrative, setIsAdministrative] = useState(false);
  const [hasIncorrectAnswer, setHasIncorrectAnswer] = useState(false);
  const [tooEasy, setTooEasy] = useState(false);
  const [poorlyWritten, setPoorlyWritten] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [submitted, setSubmitted] = useState<RatingResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  const canSubmit = (isAdministrative || hasIncorrectAnswer || tooEasy || poorlyWritten) && !submitting;

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!canSubmit) return;

    setSubmitting(true);
    setError(null);
    try {
      const rating = await api.submitRating(questionId, {
        is_administrative: isAdministrative,
        has_incorrect_answer: hasIncorrectAnswer,
        too_easy: tooEasy,
        poorly_written: poorlyWritten,
      });
      setSubmitted(rating);
      onSubmitted?.(rating);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSubmitting(false);
    }
  }

  if (submitted) {
    return (
      <p style={{ color: colors.textMuted }}>
        {submitted.question_hidden
          ? "Thanks - this question is now hidden from quizzes. You can restore it on the Admin page."
          : "Thanks - feedback recorded."}
      </p>
    );
  }

  const labelStyle = { alignItems: "center" as const, display: "flex", gap: 8, padding: "4px 0" };
  const buttonStyle = {
    background: "transparent",
    border: `1px solid ${colors.border}`,
    borderRadius: radii.sm,
    color: colors.text,
    cursor: "pointer",
    fontFamily: fonts.body,
    marginTop: 8,
    padding: "8px 14px",
  };

  return (
    <form onSubmit={handleSubmit} style={{ margin: "16px 0" }}>
      <p style={{ color: colors.textMuted, fontSize: 13 }}>
        Quick feedback (optional). To report a wrong answer and give your source for review, use
        &quot;Dispute this item&quot; instead.
      </p>
      <label style={labelStyle}>
        <input type="checkbox" checked={isAdministrative} onChange={(e) => setIsAdministrative(e.target.checked)} />
        Administrative content, not a real question
      </label>
      <label style={labelStyle}>
        <input type="checkbox" checked={hasIncorrectAnswer} onChange={(e) => setHasIncorrectAnswer(e.target.checked)} />
        Has an incorrect answer
      </label>
      <label style={labelStyle}>
        <input type="checkbox" checked={tooEasy} onChange={(e) => setTooEasy(e.target.checked)} />
        Too easy / low value
      </label>
      <label style={labelStyle}>
        <input type="checkbox" checked={poorlyWritten} onChange={(e) => setPoorlyWritten(e.target.checked)} />
        Poorly written
      </label>
      {error && (
        <p role="alert" style={{ color: colors.red }}>
          {error}
        </p>
      )}
      <button type="submit" disabled={!canSubmit} style={buttonStyle}>
        {submitting ? "Submitting..." : "Submit feedback"}
      </button>
    </form>
  );
}
