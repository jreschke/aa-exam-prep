import { useRouter } from "next/router";
import { useState, type FormEvent } from "react";
import Link from "next/link";

import { Captcha, captchaEnabled } from "@/components/Captcha";
import { supabase } from "@/lib/supabaseClient";

export default function LoginPage() {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [captchaToken, setCaptchaToken] = useState<string | null>(null);
  const [captchaAttempt, setCaptchaAttempt] = useState(0);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setSubmitting(true);
    setError(null);

    const { error: signInError } = await supabase.auth.signInWithPassword({
      email,
      password,
      options: { captchaToken: captchaToken ?? undefined },
    });

    setSubmitting(false);
    if (signInError) {
      setError(signInError.message);
      // A CAPTCHA token works once, so a failed attempt needs a fresh check.
      setCaptchaToken(null);
      setCaptchaAttempt((n) => n + 1);
      return;
    }
    router.push("/categories");
  }

  return (
    <main>
      <h1>Log in</h1>
      <form onSubmit={handleSubmit}>
        <label>
          Email
          <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
        </label>
        <label>
          Password
          <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} required />
        </label>
        <Captcha key={captchaAttempt} onToken={setCaptchaToken} />
        {error && <p role="alert">{error}</p>}
        <button type="submit" disabled={submitting || (captchaEnabled && !captchaToken)}>
          {submitting ? "Logging in..." : "Log in"}
        </button>
      </form>
      <p>
        No account? <Link href="/auth/signup">Sign up</Link>
      </p>
    </main>
  );
}
