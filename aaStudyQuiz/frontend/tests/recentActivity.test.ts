import { describe, expect, it } from "vitest";

import { computeDelta } from "@/lib/recentActivity";
import type { QuizAttemptResponse } from "@/lib/apiClient";

function attempt(overrides: Partial<QuizAttemptResponse>): QuizAttemptResponse {
  return {
    id: "a1",
    mode: "category",
    category_ids: ["c1"],
    category_label: "Airway Management",
    total_questions: 10,
    correct_count: 8,
    completed_at: "2026-07-01T00:00:00Z",
    ...overrides,
  };
}

describe("computeDelta", () => {
  it("returns null for comprehensive-mode attempts", () => {
    const a = attempt({ id: "a1", mode: "comprehensive", category_ids: [] });
    expect(computeDelta([a], a)).toBeNull();
  });

  it("returns null when there's no earlier attempt in the same category combination", () => {
    const a = attempt({ id: "a1" });
    const other = attempt({ id: "a2", category_ids: ["c2"], completed_at: "2026-06-01T00:00:00Z" });
    expect(computeDelta([a, other], a)).toBeNull();
  });

  it("computes accuracy-percent delta vs. the nearest earlier same-category attempt", () => {
    const older = attempt({ id: "a0", completed_at: "2026-06-01T00:00:00Z", correct_count: 5, total_questions: 10 });
    const current = attempt({ id: "a1", completed_at: "2026-07-01T00:00:00Z", correct_count: 9, total_questions: 10 });
    expect(computeDelta([older, current], current)).toBe(40);
  });

  it("matches category_ids regardless of order", () => {
    const older = attempt({
      id: "a0",
      category_ids: ["c2", "c1"],
      completed_at: "2026-06-01T00:00:00Z",
      correct_count: 5,
      total_questions: 10,
    });
    const current = attempt({
      id: "a1",
      category_ids: ["c1", "c2"],
      completed_at: "2026-07-01T00:00:00Z",
      correct_count: 5,
      total_questions: 10,
    });
    expect(computeDelta([older, current], current)).toBe(0);
  });
});
