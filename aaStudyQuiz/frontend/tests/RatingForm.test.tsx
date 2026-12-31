import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { RatingForm } from "@/components/RatingForm";

vi.mock("@/lib/apiClient", () => ({
  api: {
    submitRating: vi.fn(),
  },
}));

import { api } from "@/lib/apiClient";

describe("RatingForm", () => {
  it("disables submit until at least one flag is checked", () => {
    render(<RatingForm questionId="q-1" />);

    const submitButton = screen.getByRole("button", { name: /submit feedback/i });
    expect(submitButton).toBeDisabled();

    fireEvent.click(screen.getByLabelText(/too easy/i));
    expect(submitButton).not.toBeDisabled();
  });

  it("submits only the checked flags and shows a confirmation on success", async () => {
    vi.mocked(api.submitRating).mockResolvedValue({
      id: "r-1",
      question_id: "q-1",
      source: "human",
      is_administrative: false,
      has_incorrect_answer: false,
      too_easy: true,
      poorly_written: false,
      quality_score: null,
      question_hidden: false,
    });

    render(<RatingForm questionId="q-1" />);

    fireEvent.click(screen.getByLabelText(/too easy/i));
    fireEvent.click(screen.getByRole("button", { name: /submit feedback/i }));

    await waitFor(() => expect(screen.getByText(/thanks/i)).toBeInTheDocument());
    expect(api.submitRating).toHaveBeenCalledWith("q-1", {
      is_administrative: false,
      has_incorrect_answer: false,
      too_easy: true,
      poorly_written: false,
    });
  });

  it("tells an admin when their flag hid the question", async () => {
    vi.mocked(api.submitRating).mockResolvedValue({
      id: "r-2",
      question_id: "q-1",
      source: "human",
      is_administrative: true,
      has_incorrect_answer: false,
      too_easy: false,
      poorly_written: false,
      quality_score: null,
      question_hidden: true,
    });

    render(<RatingForm questionId="q-1" />);
    fireEvent.click(screen.getByLabelText(/administrative content/i));
    fireEvent.click(screen.getByRole("button", { name: /submit feedback/i }));

    await waitFor(() => expect(screen.getByText(/now hidden from quizzes/i)).toBeInTheDocument());
  });
});
