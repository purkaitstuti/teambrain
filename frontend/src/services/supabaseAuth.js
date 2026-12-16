import { isSupabaseConfigured, supabase } from "./supabase";

// Return the current Supabase access token, or null if unavailable.
export async function getSupabaseAccessToken() {
  if (!isSupabaseConfigured || !supabase) return null;

  const { data, error } = await supabase.auth.getSession();
  if (error) throw error;

  return data.session?.access_token || null;
}

export async function signOutSupabase() {
  if (!isSupabaseConfigured || !supabase) return;
  try {
    await supabase.auth.signOut();
  } catch {
    // Best-effort Supabase session cleanup on logout.
  }
}
