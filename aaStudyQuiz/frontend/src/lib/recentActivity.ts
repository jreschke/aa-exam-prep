import type { QuizAttemptResponse } from "@/lib/apiClient";

function sameCategories(a: string[], b: string[]): boolean {
  if (a.length !== b.length) return false;
  const sortedA = [...a].sort();
  const sortedB = [...b].sort();
  return sortedA.every((id, i) => id === sortedB[i]);
}

function accuracyPercent(attempt: QuizAttemptResponse): number {
  return Math.round((attempt.correct_count / attempt.total_questions) * 100);
}

/**
 * Accuracy-percent change vs. the nearest earlier attempt in the same
 * category combination. Comprehensive-mode attempts sample a different
 * subset of questions each time, so "same quiz" isn't a coherent
 * comparison there - always null. Null also covers the first attempt in a
 * given category combination.
 */
export function computeDelta(attempts: QuizAttemptResponse[], attempt: QuizAttemptResponse): number | null {
  if (!attempt.total_questions || attempt.mode === "comprehensive") return null;

  const previous = attempts
    .filter((a) => a.total_questions > 0 && a.id !== attempt.id && sameCategories(a.category_ids, attempt.category_ids))
    .filter((a) => new Date(a.completed_at).getTime() < new Date(attempt.completed_at).getTime())
    .sort((a, b) => new Date(b.completed_at).getTime() - new Date(a.completed_at).getTime())[0];

  if (!previous) return null;
  return accuracyPercent(attempt) - accuracyPercent(previous);
}
