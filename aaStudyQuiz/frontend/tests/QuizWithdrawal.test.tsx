import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import type { ReactNode } from "react";

vi.mock("next/router", () => ({ useRouter: () => ({ query: { sessionId: "sid" } }) }));
vi.mock("@/components/RequireAuth", () => ({ RequireAuth: ({ children }: { children: ReactNode }) => children }));
vi.mock("@/components/AppShell", () => ({ AppShell: ({ children }: { children: ReactNode }) => children }));
vi.mock("@/lib/apiClient", () => ({ api: { submitAnswer: vi.fn() } }));

import { api } from "@/lib/apiClient";
import { setQuizSession } from "@/lib/session";
import Quiz from "@/pages/quiz/[sessionId]";

it("explains a withdrawal without grading, rating or counting it", async () => {
  setQuizSession({
    sessionId: "sid", mode: "category", totalQuestions: 2, answeredCount: 1, sessionComplete: false,
    currentQuestion: { id: "qid", stem: "Sample?", options: [{ id: "a", text: "Choice" }], status: "warned" },
  });
  vi.mocked(api.submitAnswer).mockResolvedValue({
    skipped: true, is_correct: null, explanation: "", citation: {}, status: "withdrawn",
    correct_option_id: "", total_questions: 1, next_question: null, session_complete: true,
  });
  render(<Quiz />);
  fireEvent.click(screen.getByRole("radio"));
  fireEvent.click(screen.getByText("Submit answer"));
  expect(await screen.findByText(/changed or was withdrawn/)).toBeInTheDocument();
  expect(screen.queryByText(/correct!|incorrect\.|dispute this item/i)).toBeNull();
  fireEvent.click(screen.getByText("Finish"));
  expect(screen.getByText(/answered 1 of 1/)).toBeInTheDocument();
});
