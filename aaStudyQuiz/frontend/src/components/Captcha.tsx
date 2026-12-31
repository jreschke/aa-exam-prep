import { useEffect, useRef, useState } from "react";

import { colors } from "@/lib/theme";

/**
 * CAPTCHA for Supabase Auth, shown only when both NEXT_PUBLIC_CAPTCHA_PROVIDER
 * ("hcaptcha" or "turnstile") and NEXT_PUBLIC_CAPTCHA_SITE_KEY are set. Turn on
 * CAPTCHA protection in Supabase only after those are set and deployed, or every
 * login fails with "no captcha_token found". Tokens are single-use, so after
 * each attempt the page remounts this component (via `key`) to get a fresh one.
 */
const SCRIPTS = {
  hcaptcha: "https://js.hcaptcha.com/1/api.js?render=explicit",
  turnstile: "https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit",
} as const;

type Provider = keyof typeof SCRIPTS;

interface Widget {
  render(container: HTMLElement, options: Record<string, unknown>): unknown;
}

const provider = process.env.NEXT_PUBLIC_CAPTCHA_PROVIDER as Provider | undefined;
const siteKey = process.env.NEXT_PUBLIC_CAPTCHA_SITE_KEY;

export const captchaEnabled = Boolean(provider && provider in SCRIPTS && siteKey);

let scriptLoading: Promise<void> | null = null;

function loadScript(src: string): Promise<void> {
  scriptLoading ??= new Promise((resolve, reject) => {
    const script = document.createElement("script");
    script.src = src;
    script.async = true;
    script.onload = () => resolve();
    script.onerror = () => {
      scriptLoading = null;
      reject(new Error("could not load the CAPTCHA"));
    };
    document.head.appendChild(script);
  });
  return scriptLoading;
}

export function Captcha({ onToken }: { onToken: (token: string | null) => void }) {
  const container = useRef<HTMLDivElement>(null);
  const latestOnToken = useRef(onToken);
  latestOnToken.current = onToken;
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    if (!captchaEnabled || !provider) return;
    let cancelled = false;
    loadScript(SCRIPTS[provider])
      .then(() => {
        const widget = (window as unknown as Record<string, Widget | undefined>)[provider];
        if (cancelled || !container.current || !widget) return;
        widget.render(container.current, {
          sitekey: siteKey,
          callback: (token: string) => latestOnToken.current(token),
          "expired-callback": () => latestOnToken.current(null),
          "error-callback": () => latestOnToken.current(null),
        });
      })
      .catch(() => setFailed(true));
    return () => {
      cancelled = true;
    };
  }, []);

  if (!captchaEnabled) return null;
  return (
    <>
      <div ref={container} style={{ margin: "12px 0" }} />
      {failed && (
        <p role="alert" style={{ color: colors.red }}>
          The security check couldn&apos;t load. Check your connection or ad blocker, then reload the page.
        </p>
      )}
    </>
  );
}
