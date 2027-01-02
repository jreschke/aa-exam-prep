import Link from "next/link";
import { useRouter } from "next/router";
import { useEffect, useState, type CSSProperties, type ReactNode } from "react";

import { setQuizSession, useQuizSession } from "@/lib/session";
import { api } from "@/lib/apiClient";
import { supabase } from "@/lib/supabaseClient";
import { colors, fonts, radii } from "@/lib/theme";
import { useIsAdmin } from "@/lib/useIsAdmin";

const DESKTOP_BREAKPOINT = 880;

const NAV_ITEMS = [
  { key: "home", label: "Home", href: "/" },
  { key: "categories", label: "Categories", href: "/categories" },
  { key: "stats", label: "Stats", href: "/stats" },
] as const;

const ADMIN_NAV_ITEM = { key: "admin", label: "Admin", href: "/admin" } as const;

interface AppShellProps {
  active: "home" | "categories" | "stats" | "admin";
  showMobileLogout?: boolean;
  children: ReactNode;
}

export function AppShell({ active, showMobileLogout = false, children }: AppShellProps) {
  const router = useRouter();
  const [isDesktop, setIsDesktop] = useState(false);
  const quiz = useQuizSession();
  const navItems = useIsAdmin() ? [...NAV_ITEMS, ADMIN_NAV_ITEM] : NAV_ITEMS;

  useEffect(() => {
    function checkWidth() {
      setIsDesktop(window.innerWidth >= DESKTOP_BREAKPOINT);
    }
    checkWidth();
    window.addEventListener("resize", checkWidth);
    return () => window.removeEventListener("resize", checkWidth);
  }, []);

  async function handleLogout() {
    const active = quiz?.sessionId;
    setQuizSession(null);
    if (active) await api.exitSession(active).catch(() => undefined);
    await supabase.auth.signOut();
    router.push("/auth/login");
  }

  const logoutButton = (
    <button
      onClick={handleLogout}
      style={{
        background: "transparent",
        border: `1px solid ${colors.border}`,
        borderRadius: radii.sm,
        color: colors.textMuted,
        cursor: "pointer",
        fontFamily: fonts.body,
        padding: "8px 12px",
      }}
    >
      Log out
    </button>
  );

  function navButtonStyle(key: string): CSSProperties {
    const isActive = key === active;
    return {
      alignItems: "center",
      background: isActive ? colors.border : "transparent",
      border: "none",
      borderRadius: radii.sm,
      color: isActive ? colors.cyan : colors.textMuted,
      cursor: "pointer",
      display: "flex",
      fontFamily: fonts.body,
      fontWeight: isActive ? 600 : 500,
      padding: "10px 14px",
      textDecoration: "none",
    };
  }

  return (
    <div style={{ background: colors.bg, minHeight: "100vh" }}>
      {isDesktop ? (
        <aside
          style={{
            background: colors.surface,
            borderRight: `1px solid ${colors.border}`,
            bottom: 0,
            display: "flex",
            flexDirection: "column",
            gap: 4,
            left: 0,
            padding: 24,
            position: "fixed",
            top: 0,
            width: 220,
          }}
        >
          <div
            style={{
              alignItems: "center",
              color: colors.text,
              display: "flex",
              fontFamily: fonts.heading,
              fontSize: 15,
              fontWeight: 700,
              gap: 8,
              marginBottom: 32,
            }}
          >
            <span style={{ background: colors.cyan, borderRadius: "50%", display: "inline-block", height: 8, width: 8 }} />
            ANESTHESIA PREP
          </div>
          {navItems.map((item) => (
            <Link key={item.key} href={item.href} style={navButtonStyle(item.key)}>
              {item.label}
            </Link>
          ))}
          <div style={{ marginTop: "auto" }}>{logoutButton}</div>
        </aside>
      ) : (
        <>
          <header
            style={{
              alignItems: "center",
              background: colors.surface,
              borderBottom: `1px solid ${colors.border}`,
              display: "flex",
              height: 56,
              justifyContent: "space-between",
              padding: "0 16px",
              position: "sticky",
              top: 0,
              zIndex: 10,
            }}
          >
            <div
              style={{
                alignItems: "center",
                color: colors.text,
                display: "flex",
                fontFamily: fonts.heading,
                fontSize: 14,
                fontWeight: 700,
                gap: 8,
              }}
            >
              <span style={{ background: colors.cyan, borderRadius: "50%", display: "inline-block", height: 8, width: 8 }} />
              ANESTHESIA PREP
            </div>
            {showMobileLogout && logoutButton}
          </header>
          <nav
            style={{
              alignItems: "center",
              background: colors.surface,
              borderTop: `1px solid ${colors.border}`,
              bottom: 0,
              display: "flex",
              height: 64,
              justifyContent: "space-around",
              left: 0,
              position: "fixed",
              right: 0,
              zIndex: 10,
            }}
          >
            {navItems.map((item) => (
              <Link
                key={item.key}
                href={item.href}
                style={{
                  ...navButtonStyle(item.key),
                  flexDirection: "column",
                  fontSize: 12,
                  gap: 2,
                }}
              >
                {item.label}
              </Link>
            ))}
          </nav>
        </>
      )}

      <main
        style={{
          marginLeft: isDesktop ? 220 : 0,
          maxWidth: isDesktop ? 1160 : 600,
          padding: isDesktop ? "32px 40px" : "20px 16px 96px",
        }}
      >
        {children}
      </main>
    </div>
  );
}
