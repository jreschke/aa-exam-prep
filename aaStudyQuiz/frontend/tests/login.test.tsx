import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const state = vi.hoisted(() => ({ captchaOn: false }));
const signInWithPassword = vi.hoisted(() => vi.fn());

vi.mock("@/components/Captcha", () => ({
  get captchaEnabled() {
    return state.captchaOn;
  },
  Captcha: ({ onToken }: { onToken: (token: string | null) => void }) =>
    state.captchaOn ? (
      <button type="button" onClick={() => onToken("captcha-token")}>
        solve captcha
      </button>
    ) : null,
}));
vi.mock("@/lib/supabaseClient", () => ({ supabase: { auth: { signInWithPassword } } }));
vi.mock("next/router", () => ({ useRouter: () => ({ push: vi.fn() }) }));

import LoginPage from "@/pages/auth/login";

function fillIn() {
  fireEvent.change(screen.getByLabelText(/email/i), { target: { value: "a@b.co" } });
  fireEvent.change(screen.getByLabelText(/password/i), { target: { value: "secret1" } });
}

describe("LoginPage", () => {
  beforeEach(() => {
    signInWithPassword.mockReset();
    signInWithPassword.mockResolvedValue({ error: null });
  });

  it("logs in with no CAPTCHA when none is configured", async () => {
    state.captchaOn = false;
    render(<LoginPage />);
    fillIn();
    fireEvent.click(screen.getByRole("button", { name: /log in/i }));

    await waitFor(() => expect(signInWithPassword).toHaveBeenCalled());
    expect(signInWithPassword.mock.calls[0][0].options.captchaToken).toBeUndefined();
  });

  it("waits for the CAPTCHA, sends its token, and needs a new one after a failed attempt", async () => {
    state.captchaOn = true;
    signInWithPassword.mockResolvedValue({ error: { message: "Invalid login credentials" } });
    render(<LoginPage />);
    fillIn();
    const submit = screen.getByRole("button", { name: /log in/i });
    expect(submit).toBeDisabled();

    fireEvent.click(screen.getByRole("button", { name: /solve captcha/i }));
    expect(submit).not.toBeDisabled();
    fireEvent.click(submit);

    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent(/invalid login/i));
    expect(signInWithPassword.mock.calls[0][0].options.captchaToken).toBe("captcha-token");
    expect(screen.getByRole("button", { name: /log in/i })).toBeDisabled();
  });
});
