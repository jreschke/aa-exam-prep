import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { DisputeForm } from "@/components/DisputeForm";

vi.mock("@/lib/apiClient", () => ({
  api: {
    submitDispute: vi.fn(),
  },
}));

import { api } from "@/lib/apiClient";

describe("DisputeForm", () => {
  it("disables submit until both fields are filled in", () => {
    render(<DisputeForm questionId="q-1" />);

    const submitButton = screen.getByRole("button", { name: /submit dispute/i });
    expect(submitButton).toBeDisabled();

    fireEvent.change(screen.getByLabelText(/what's wrong with this item\?/i), {
      target: { value: "The dosage seems wrong." },
    });
    expect(submitButton).toBeDisabled(); // only one field filled

    fireEvent.change(screen.getByLabelText(/your supporting source/i), {
      target: { value: "Slide 12 says 0.5mg/kg." },
    });
    expect(submitButton).not.toBeDisabled(); // both fields filled
  });

  it("keeps submit disabled when a field is whitespace-only", () => {
    render(<DisputeForm questionId="q-1" />);

    fireEvent.change(screen.getByLabelText(/what's wrong with this item\?/i), {
      target: { value: "   " },
    });
    fireEvent.change(screen.getByLabelText(/your supporting source/i), {
      target: { value: "A real source" },
    });

    expect(screen.getByRole("button", { name: /submit dispute/i })).toBeDisabled();
  });

  it("submits both fields and shows the confirmation on success", async () => {
    vi.mocked(api.submitDispute).mockResolvedValue({
      id: "d-1",
      question_id: "q-1",
      status: "open",
      claimed_error: "The dosage seems wrong.",
      user_source: "Slide 12 says 0.5mg/kg.",
      lead_locator: "slide 12",
    });

    render(<DisputeForm questionId="q-1" />);

    fireEvent.change(screen.getByLabelText(/what's wrong with this item\?/i), {
      target: { value: "The dosage seems wrong." },
    });
    fireEvent.change(screen.getByLabelText(/your supporting source/i), {
      target: { value: "Slide 12 says 0.5mg/kg." },
    });
    fireEvent.click(screen.getByRole("button", { name: /submit dispute/i }));

    await waitFor(() => expect(screen.getByText(/dispute submitted/i)).toBeInTheDocument());
    expect(api.submitDispute).toHaveBeenCalledWith("q-1", "The dosage seems wrong.", "Slide 12 says 0.5mg/kg.", undefined);
  });
});
