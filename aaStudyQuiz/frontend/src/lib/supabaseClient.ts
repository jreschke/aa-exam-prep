import { createClient } from "@supabase/supabase-js";

const supabaseUrl = process.env.NEXT_PUBLIC_SUPABASE_URL ?? "";
const supabaseAnonKey = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY ?? "";

// A missing/placeholder key shouldn't crash the build (e.g. CI without
// secrets) - it'll just fail at runtime when auth is actually attempted,
// with a clear Supabase error rather than a cryptic bundler failure.
export const supabase = createClient(
  supabaseUrl || "https://placeholder.supabase.co",
  supabaseAnonKey || "placeholder-anon-key"
);
