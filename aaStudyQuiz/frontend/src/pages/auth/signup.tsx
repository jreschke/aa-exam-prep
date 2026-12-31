import { useRouter } from "next/router";
import { useState, type FormEvent } from "react";
import Link from "next/link";

import { Captcha, captchaEnabled } from "@/components/Captcha";
import { supabase } from "@/lib/supabaseClient";

export default function SignupPage() {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [confirmationSent, setConfirmationSent] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [captchaToken, setCaptchaToken] = useState<string | null>(null);
  const [captchaAttempt, setCaptchaAttempt] = useState(0);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setSubmitting(true);
    setError(null);

    const { data, error: signUpError } = await supabase.auth.signUp({
      email,
      password,
      options: { captchaToken: captchaToken ?? undefined },
    });

    setSubmitting(false);
    if (signUpError) {
      setError(signUpError.message);
      // A CAPTCHA token works once, so a failed attempt needs a fresh check.
      setCaptchaToken(null);
      setCaptchaAttempt((n) => n + 1);
      return;
    }

    // Supabase issues a session immediately only when email confirmation is
    // disabled for the project; otherwise the user must confirm by email first.
    if (data.session) {
      router.push("/categories");
    } else {
      setConfirmationSent(true);
    }
  }

  if (confirmationSent) {
    return (
      <main>
        <h1>Check your email</h1>
        <p>We sent a confirmation link to {email}. Confirm it, then log in.</p>
        <Link href="/auth/login">Back to login</Link>
      </main>
    );
  }

  return (
    <main>
      <h1>Sign up</h1>
      <form onSubmit={handleSubmit}>
        <label>
          Email
          <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
        </label>
        <label>
          Password
          <input
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            minLength={6}
            required
          />
        </label>
        <Captcha key={captchaAttempt} onToken={setCaptchaToken} />
        {error && <p role="alert">{error}</p>}
        <button type="submit" disabled={submitting || (captchaEnabled && !captchaToken)}>
          {submitting ? "Signing up..." : "Sign up"}
        </button>
      </form>
      <p>
        Already have an account? <Link href="/auth/login">Log in</Link>
      </p>
    </main>
  );
}
