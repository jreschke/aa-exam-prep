import { FolderSettings } from "@/components/LocalPresentations";
import Link from "next/link";
import { useEffect, useState } from "react";

import { AppShell } from "@/components/AppShell";
import { RequireAuth } from "@/components/RequireAuth";
import { api, type QuizAttemptResponse } from "@/lib/apiClient";
import { computeDelta } from "@/lib/recentActivity";
import { colors, fonts, radii } from "@/lib/theme";
import { useAuth } from "@/lib/useAuth";

const relativeTimeFormatter = new Intl.RelativeTimeFormat("en", { numeric: "auto" });

function relativeDate(isoDate: string): string {
  const diffMs = new Date(isoDate).getTime() - Date.now();
  const diffDays = Math.round(diffMs / (1000 * 60 * 60 * 24));
  if (Math.abs(diffDays) < 1) {
    const diffHours = Math.round(diffMs / (1000 * 60 * 60));
    return relativeTimeFormatter.format(diffHours, "hour");
  }
  return relativeTimeFormatter.format(diffDays, "day");
}

function welcomeName(user: { user_metadata?: { full_name?: string; name?: string }; email?: string }): string {
  const name =
    user.user_metadata?.full_name ??
    user.user_metadata?.name ??
    (user.email ? user.email.split("@")[0] : null);
  if (!name) return "Welcome back";
  return `Welcome back, ${name.charAt(0).toUpperCase()}${name.slice(1)}`;
}

const cardStyle = {
  background: colors.card,
  border: `1px solid ${colors.border}`,
  borderRadius: radii.lg,
  padding: 16,
};

function ActionCard({ href, title, subtitle }: { href: string; title: string; subtitle: string }) {
  return (
    <Link
      href={href}
      style={{
        ...cardStyle,
        color: colors.text,
        display: "block",
        flex: "1 1 220px",
        textDecoration: "none",
      }}
    >
      <div style={{ fontFamily: fonts.heading, fontSize: 16, fontWeight: 700, marginBottom: 4 }}>{title}</div>
      <div style={{ color: colors.textMuted, fontSize: 14 }}>{subtitle}</div>
    </Link>
  );
}

function RecentActivityCard({ attempt, delta }: { attempt: QuizAttemptResponse; delta: number | null }) {
  const pct = attempt.total_questions ? Math.round((attempt.correct_count / attempt.total_questions) * 100) : 0;
  const scoreColor = pct >= 70 ? colors.green : colors.red;
  const deltaLabel = delta === null ? null : delta === 0 ? "No change" : `${delta > 0 ? "↑" : "↓"} ${Math.abs(delta)}%`;

  return (
    <div style={{ ...cardStyle, flex: "1 1 240px" }}>
      <div style={{ fontWeight: 600, marginBottom: 4 }}>{attempt.category_label}</div>
      <div style={{ color: colors.textMuted, fontSize: 13, marginBottom: 8 }}>{relativeDate(attempt.completed_at)}</div>
      <div style={{ alignItems: "baseline", display: "flex", gap: 8 }}>
        <span style={{ color: attempt.total_questions ? scoreColor : colors.textMuted, fontFamily: fonts.heading, fontSize: 20, fontWeight: 700 }}>
          {attempt.total_questions ? `${attempt.correct_count}/${attempt.total_questions}` : "Unscored"}
        </span>
        {attempt.adjusted_at && <small>Adjusted</small>}
        {!attempt.started_at && <small>Originally recorded</small>}
        {deltaLabel && <span style={{ color: colors.textMuted, fontSize: 13 }}>{deltaLabel}</span>}
      </div>
    </div>
  );
}

function Home() {
  const { user } = useAuth();
  const [attempts, setAttempts] = useState<QuizAttemptResponse[]>([]);

  useEffect(() => {
    if (!user) return;
    api.listQuizAttempts(user.id, 20).then(setAttempts).catch(() => setAttempts([]));
  }, [user]);

  return (
    <>
      <h1 style={{ fontFamily: fonts.heading, fontSize: 24 }}>{user ? welcomeName(user) : "Welcome back"}</h1>

      {attempts.length > 0 && (
        <section style={{ marginBottom: 32 }}>
          <h2 style={{ color: colors.textMuted, fontSize: 14, fontWeight: 600, textTransform: "uppercase" }}>
            Recent activity
          </h2>
          <div style={{ display: "flex", flexWrap: "wrap", gap: 12 }}>
            {attempts.map((attempt) => (
              <RecentActivityCard key={attempt.id} attempt={attempt} delta={computeDelta(attempts, attempt)} />
            ))}
          </div>
        </section>
      )}

      <div style={{ display: "flex", flexWrap: "wrap", gap: 12 }}>
        <ActionCard href="/categories" title="Study by category" subtitle="Pick specific sub-categories to focus on" />
        <ActionCard href="/comprehensive" title="Comprehensive quiz" subtitle="A weighted mix across all categories" />
        <ActionCard href="/stats" title="My stats" subtitle="See mastery progress and accuracy" />
      </div>
      <FolderSettings />
    </>
  );
}

export default function IndexPage() {
  return (
    <RequireAuth>
      <AppShell active="home" showMobileLogout>
        <Home />
      </AppShell>
    </RequireAuth>
  );
}
