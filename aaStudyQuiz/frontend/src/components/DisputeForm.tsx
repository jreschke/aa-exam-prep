import { useState, type FormEvent } from "react";

import { api, type DisputeResponse } from "@/lib/apiClient";
import { colors, fonts, radii } from "@/lib/theme";

interface DisputeFormProps {
  questionId: string;
  attemptId?: string;
  onSubmitted?: (dispute: DisputeResponse) => void;
}

/** T057 (FR-004): submit is disabled until both claimed_error and user_source are filled in. */
export function DisputeForm({ questionId, attemptId, onSubmitted }: DisputeFormProps) {
  const [claimedError, setClaimedError] = useState("");
  const [userSource, setUserSource] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [submitted, setSubmitted] = useState<DisputeResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  const canSubmit = claimedError.trim().length > 0 && userSource.trim().length > 0 && !submitting;

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!canSubmit) return;

    setSubmitting(true);
    setError(null);
    try {
      const dispute = await api.submitDispute(questionId, claimedError, userSource, attemptId);
      setSubmitted(dispute);
      onSubmitted?.(dispute);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSubmitting(false);
    }
  }

  if (submitted) {
    return (
      <p style={{ color: colors.textMuted }}>
        Dispute submitted - it will be reviewed.
        {submitted.lead_locator && ` A related source passage was found: ${submitted.lead_locator}.`}
      </p>
    );
  }

  const textareaStyle = {
    background: colors.surface,
    border: `1px solid ${colors.border}`,
    borderRadius: radii.sm,
    color: colors.text,
    display: "block",
    fontFamily: fonts.body,
    marginTop: 4,
    padding: 10,
    width: "100%",
  };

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
      <label style={{ display: "block", marginBottom: 12 }}>
        What&apos;s wrong with this item?
        <textarea
          value={claimedError}
          onChange={(e) => setClaimedError(e.target.value)}
          placeholder="e.g. the dosage listed doesn't match the cited slide"
          required
          style={textareaStyle}
        />
      </label>
      <label style={{ display: "block", marginBottom: 12 }}>
        Your supporting source
        <textarea
          value={userSource}
          onChange={(e) => setUserSource(e.target.value)}
          placeholder="e.g. Slide 12 of the Pharmacology deck states 0.5mg/kg"
          required
          style={textareaStyle}
        />
      </label>
      {error && (
        <p role="alert" style={{ color: colors.red }}>
          {error}
        </p>
      )}
      <button type="submit" disabled={!canSubmit} style={buttonStyle}>
        {submitting ? "Submitting..." : "Submit dispute"}
      </button>
    </form>
  );
}
