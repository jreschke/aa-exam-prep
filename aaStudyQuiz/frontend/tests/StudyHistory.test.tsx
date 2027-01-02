import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { Attempt, exportAttempts } from "@/components/StudyHistory";
import { api, type HistoryAttempt } from "@/lib/apiClient";
import { computeDelta } from "@/lib/recentActivity";

vi.mock("@/lib/apiClient", () => ({ api: { history: vi.fn() } }));
vi.mock("@/components/SourceReference", () => ({ SourceReference: () => null }));

const date = "2027-01-01T00:00:00Z";
const quiz: HistoryAttempt = {
  id: "1", mode: "category", category_ids: ["id"], category_label: "Topic", completed_at: date,
  started_at: date, adjusted_at: date, original_correct: 0, original_total: 1, correct_count: 0, total_questions: 0,
  answers: [{ position: 1, question_id: "qid", version: 2, topic: "Topic", stem: "Sample?", selected: "b",
    answered_at: date, original_correct: false, citation: {}, explanation: "Old key", reason: "Invalid question",
    invalidated_at: date, options: [{ id: "b", text: "Blue", is_correct: false }, { id: "a", text: "Red", is_correct: true }] }],
};

it("preserves choices and identifies withdrawn answers without giving a zero grade", () => {
  render(<Attempt item={quiz} />);
  fireEvent.click(screen.getByText(/Unscored/));
  expect(screen.getByText(/Originally 0\/1/)).toBeInTheDocument();
  expect(screen.getByText(/Removed from scoring/)).toBeInTheDocument();
  expect(screen.getByText(/Your choice/).parentElement).toHaveTextContent("Blue");
  expect(computeDelta([], { ...quiz, completed_at: date })).toBeNull();
});

it("exports every page even when there are more than 10,000 records", async () => {
  vi.mocked(api.history).mockImplementation(async (_, offset = 0) =>
    ({ items: Array(offset < 10000 ? 100 : 1).fill(quiz), more: offset < 10000 }));
  expect(await exportAttempts("student")).toHaveLength(10001);
});
