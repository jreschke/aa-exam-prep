import { useRouter } from "next/router";
import { useEffect } from "react";
import type { ReactNode } from "react";

import { useAuth } from "@/lib/useAuth";

/** Route guard (T060): redirects to /auth/login when no Supabase session is present. */
export function RequireAuth({ children }: { children: ReactNode }) {
  const { user, loading } = useAuth();
  const router = useRouter();

  useEffect(() => {
    if (!loading && !user) {
      router.replace("/auth/login");
    }
  }, [loading, user, router]);

  if (loading || !user) {
    return <p>Loading…</p>;
  }

  return <>{children}</>;
}
