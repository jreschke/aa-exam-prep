import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

vi.mock("@/lib/apiClient", () => ({
  api: {
    listOpenDisputes: vi.fn(),
    listFlaggedQuestions: vi.fn(),
    resolveDispute: vi.fn(),
    hideQuestion: vi.fn(),
    restoreQuestion: vi.fn(),
  },
}));

import { api } from "@/lib/apiClient";
import { AdminReview } from "@/pages/admin";

const question = {
  id: "q-1",
  stem: "What is the induction dose of propofol?",
  options: [
    { id: "a", text: "1.5-2.5 mg/kg", is_correct: true },
    { id: "b", text: "10 mg/kg", is_correct: false },
  ],
  explanation: "Per the slide.",
  citation: { locator: "page 12" },
  status: "warned",
  hidden_by_admin: false,
};

describe("AdminReview", () => {
  it("accepts a dispute with the reviewer's notes and drops it from the list", async () => {
    vi.mocked(api.listOpenDisputes).mockResolvedValue([
      { id: "d-1", claimed_error: "Wrong dose", user_source: "Slide 12", created_at: "2026-11-07T00:00:00Z", question },
    ]);
    vi.mocked(api.listFlaggedQuestions).mockResolvedValue([]);
    vi.mocked(api.resolveDispute).mockResolvedValue({} as never);

    render(<AdminReview />);
    await screen.findByText(/wrong dose/i);
    expect(screen.getByText(/1.5-2.5 mg\/kg \(marked correct\)/)).toBeInTheDocument();

    const accept = screen.getByRole("button", { name: /accept dispute/i });
    expect(accept).toBeDisabled();
    expect(accept).toHaveStyle({ opacity: "0.45" });
    expect(screen.getByText(/fill in "what you found" to accept/i)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText(/what you found/i), { target: { value: "Slide says 2 mg/kg" } });
    fireEvent.click(accept);

    await waitFor(() => expect(screen.queryByText(/wrong dose/i)).not.toBeInTheDocument());
    expect(api.resolveDispute).toHaveBeenCalledWith("d-1", {
      outcome: "validated",
      changed_component: "question_direct_edit",
      description: "Slide says 2 mg/kg",
      exclude_question: true,
    });
  });

  it("restores a question the admin hid", async () => {
    const hidden = { ...question, status: "excluded", hidden_by_admin: true };
    vi.mocked(api.listOpenDisputes).mockResolvedValue([]);
    vi.mocked(api.listFlaggedQuestions).mockResolvedValue([
      { flagged_at: "2026-11-07T00:00:00Z", is_administrative: true, has_incorrect_answer: false, question: hidden },
    ]);
    vi.mocked(api.restoreQuestion).mockResolvedValue(question);

    render(<AdminReview />);
    fireEvent.click(await screen.findByRole("button", { name: /restore to quizzes/i }));

    await screen.findByText(/live in quizzes/i);
    expect(screen.getByRole("status")).toHaveTextContent(/restored/i);
    expect(api.restoreQuestion).toHaveBeenCalledWith("q-1");
  });

  it("says plainly when a question has been hidden", async () => {
    vi.mocked(api.listOpenDisputes).mockResolvedValue([]);
    vi.mocked(api.listFlaggedQuestions).mockResolvedValue([
      { flagged_at: "2026-11-07T00:00:00Z", is_administrative: true, has_incorrect_answer: false, question },
    ]);
    vi.mocked(api.hideQuestion).mockResolvedValue({ ...question, status: "excluded", hidden_by_admin: true });

    render(<AdminReview />);
    fireEvent.click(await screen.findByRole("button", { name: /hide from quizzes/i }));

    expect(await screen.findByRole("status")).toHaveTextContent(/hidden - students won't see/i);
    expect(screen.getByRole("button", { name: /restore to quizzes/i })).toBeInTheDocument();
  });

  it("tells a non-admin the page is not for them", async () => {
    vi.mocked(api.listOpenDisputes).mockRejectedValue(new Error("403 Forbidden"));
    vi.mocked(api.listFlaggedQuestions).mockResolvedValue([]);
    render(<AdminReview />);
    await screen.findByText(/for admins only/i);
  });
});
