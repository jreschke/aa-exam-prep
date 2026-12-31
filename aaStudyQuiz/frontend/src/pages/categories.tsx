import { useRouter } from "next/router";
import { useEffect, useState } from "react";

import { AppShell } from "@/components/AppShell";
import { RequireAuth } from "@/components/RequireAuth";
import { api, type TaxonomyCategory } from "@/lib/apiClient";
import { setQuizSession } from "@/lib/session";
import { colors, fonts, radii } from "@/lib/theme";

const cardStyle = {
  background: colors.card,
  border: `1px solid ${colors.border}`,
  borderRadius: radii.lg,
  marginBottom: 16,
  padding: 16,
};

const checkboxLabelStyle = {
  alignItems: "center" as const,
  cursor: "pointer",
  display: "flex",
  gap: 8,
  padding: "6px 0",
};

const primaryButtonStyle = {
  background: colors.cyan,
  border: "none",
  borderRadius: radii.sm,
  color: colors.bg,
  cursor: "pointer",
  fontFamily: fonts.body,
  fontWeight: 600,
  padding: "12px 20px",
};

function CategorySelection() {
  const router = useRouter();
  const [topLevel, setTopLevel] = useState<TaxonomyCategory[]>([]);
  const [subCategories, setSubCategories] = useState<Record<string, TaxonomyCategory[]>>({});
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [loading, setLoading] = useState(true);
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .listCategories()
      .then(async (all) => {
        const parents = all.filter((c) => c.parent_id === null);
        setTopLevel(parents);

        const bySubParent: Record<string, TaxonomyCategory[]> = {};
        for (const category of all) {
          if (category.parent_id !== null) {
            bySubParent[category.parent_id] = [...(bySubParent[category.parent_id] ?? []), category];
          }
        }
        setSubCategories(bySubParent);
      })
      .catch((err: Error) => setError(err.message))
      .finally(() => setLoading(false));
  }, []);

  function toggle(id: string) {
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(id)) {
        next.delete(id);
      } else {
        next.add(id);
      }
      return next;
    });
  }

  async function startQuiz() {
    if (selected.size === 0) return;
    setStarting(true);
    setError(null);
    try {
      const session = await api.startCategorySession(Array.from(selected));
      setQuizSession({
        sessionId: session.session_id,
        mode: session.mode,
        totalQuestions: session.total_questions,
        answeredCount: 0,
        currentQuestion: session.first_question,
        sessionComplete: false,
      });
      router.push(`/quiz/${session.session_id}`);
    } catch (err) {
      setError((err as Error).message);
      setStarting(false);
    }
  }

  if (loading) return <p style={{ color: colors.textMuted }}>Loading categories...</p>;

  return (
    <>
      <h1 style={{ fontFamily: fonts.heading, fontSize: 24, marginBottom: 20 }}>Study by category</h1>
      {error && (
        <p role="alert" style={{ color: colors.red }}>
          {error}
        </p>
      )}
      {topLevel.map((parent) => (
        <fieldset key={parent.id} style={{ ...cardStyle, border: `1px solid ${colors.border}` }}>
          <legend style={{ color: colors.cyan, fontFamily: fonts.heading, fontSize: 24, fontWeight: 600, padding: "0 6px" }}>
            {parent.name}
          </legend>
          {(subCategories[parent.id] ?? []).map((sub) => (
            <label key={sub.id} style={checkboxLabelStyle}>
              <input type="checkbox" checked={selected.has(sub.id)} onChange={() => toggle(sub.id)} />
              {sub.name}
            </label>
          ))}
        </fieldset>
      ))}
      <button onClick={startQuiz} disabled={selected.size === 0 || starting} style={primaryButtonStyle}>
        {starting ? "Starting..." : `Start quiz (${selected.size} selected)`}
      </button>
    </>
  );
}

export default function CategoriesPage() {
  return (
    <RequireAuth>
      <AppShell active="categories">
        <CategorySelection />
      </AppShell>
    </RequireAuth>
  );
}
