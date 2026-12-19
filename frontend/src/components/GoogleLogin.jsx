import { useEffect, useRef, useState } from "react";
import { AlertCircle, Loader2 } from "lucide-react";
import { isSupabaseConfigured, supabase } from "../services/supabase";
import { signOutSupabase } from "../services/supabaseAuth";
import { humanGoogleLogin } from "../services/api";

function GoogleIcon() {
  return (
    <svg width="16" height="16" viewBox="0 0 24 24" aria-hidden="true">
      <path
        fill="#4285F4"
        d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92c-.26 1.37-1.04 2.53-2.21 3.31v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.09z"
      />
      <path
        fill="#34A853"
        d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z"
      />
      <path
        fill="#FBBC05"
        d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.07H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.93l2.85-2.22.81-.62z"
      />
      <path
        fill="#EA4335"
        d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.07l3.66 2.84c.87-2.6 3.3-4.53 6.16-4.53z"
      />
    </svg>
  );
}

function readOAuthCallbackError() {
  const searchParams = new URLSearchParams(window.location.search);
  const hashParams = new URLSearchParams(window.location.hash.replace(/^#/, ""));
  const errDesc =
    searchParams.get("error_description") ||
    hashParams.get("error_description") ||
    searchParams.get("error") ||
    hashParams.get("error");
  return errDesc ? errDesc.replace(/\+/g, " ") : "";
}

function clearOAuthUrlParams() {
  const url = new URL(window.location.href);
  const hasOAuthSearch =
    url.searchParams.has("code") ||
    url.searchParams.has("state") ||
    url.searchParams.has("error") ||
    url.searchParams.has("error_description");
  const hasOAuthHash =
    url.hash.includes("access_token") ||
    url.hash.includes("refresh_token") ||
    url.hash.includes("error");
  if (hasOAuthSearch || hasOAuthHash) {
    window.history.replaceState({}, document.title, url.pathname);
  }
}

export default function GoogleLogin({ onLoggedIn, onError, disabled = false, initialError = "" }) {
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(initialError);
  const exchangedTokenRef = useRef(null);
  const onLoggedInRef = useRef(onLoggedIn);
  const onErrorRef = useRef(onError);

  useEffect(() => {
    onLoggedInRef.current = onLoggedIn;
  }, [onLoggedIn]);

  useEffect(() => {
    onErrorRef.current = onError;
  }, [onError]);

  useEffect(() => {
    if (initialError) setError(initialError);
  }, [initialError]);

  useEffect(() => {
    const callbackError = readOAuthCallbackError();
    if (callbackError) {
      console.error("[GoogleLogin] OAuth callback error:", callbackError);
      setError(callbackError);
      onErrorRef.current?.(callbackError);
      clearOAuthUrlParams();
      return;
    }

    if (!isSupabaseConfigured || !supabase) {
      console.error("[GoogleLogin] Supabase not configured. Set VITE_SUPABASE_URL and VITE_SUPABASE_PUBLISHABLE_KEY.");
      return;
    }
    console.log("[GoogleLogin] Supabase client initialized. Checking for OAuth callback...");
    let mounted = true;

    const exchangeSession = async (session, source) => {
      const accessToken = session?.access_token;
      if (!accessToken || exchangedTokenRef.current === accessToken) return;
      exchangedTokenRef.current = accessToken;
      if (mounted) {
        setLoading(true);
        setError("");
      }
      console.log(`[GoogleLogin] Exchanging Supabase session for TeamBrain token (source: ${source})...`);
      try {
        const data = await humanGoogleLogin(accessToken);
        clearOAuthUrlParams();
        console.log("[GoogleLogin] TeamBrain token issued successfully. User:", data.user);
        // Call onLoggedIn even if React StrictMode ran cleanup while the request was in flight,
        // otherwise the token is saved to storage but the UI stays on the landing page until refresh.
        if (onLoggedInRef.current) {
          onLoggedInRef.current(data.user);
        }
      } catch (err) {
        exchangedTokenRef.current = null;
        await signOutSupabase();
        clearOAuthUrlParams();
        console.error("[GoogleLogin] Token exchange failed:", err);
        const msg = err.message || "Failed to complete Google sign-in.";
        if (mounted) {
          setError(msg);
          setLoading(false);
        }
        onErrorRef.current?.(msg);
      }
    };

    // Always register the auth state listener so SIGNED_IN / TOKEN_REFRESHED
    // events are handled after the component mounts.
    const { data: listener } = supabase.auth.onAuthStateChange(
      (_event, newSession) => {
        console.log("[GoogleLogin] Auth state change:", _event, newSession ? "session present" : "no session");
        if (mounted && newSession && (_event === "INITIAL_SESSION" || _event === "SIGNED_IN" || _event === "TOKEN_REFRESHED")) {
          exchangeSession(newSession, _event);
        }
      }
    );

    // 1. Handle OAuth callback from URL fragment (implicit flow).
    // Supabase's built-in _getSessionFromURL requires access_token, expires_in,
    // refresh_token AND token_type in the fragment. Google's implicit redirect
    // frequently omits refresh_token, so Supabase silently fails to save the
    // session and getSession() returns null. We read the access_token directly
    // from the fragment and exchange it with the backend.
    const hashParams = new URLSearchParams(window.location.hash.replace(/^#/, ""));
    const fragmentAccessToken = hashParams.get("access_token");

    if (fragmentAccessToken) {
      console.log("[GoogleLogin] Found access_token in URL fragment. Exchanging directly...");
      exchangeSession({ access_token: fragmentAccessToken }, "url-fragment");
    } else {
      // 2. No fragment token: check for an existing Supabase session (page refresh).
      supabase.auth.getSession().then(({ data, error: sessionErr }) => {
        if (!mounted) return;
        if (sessionErr) {
          console.error("[GoogleLogin] getSession error:", sessionErr);
          setError(sessionErr.message);
          return;
        }
        if (data?.session) {
          console.log("[GoogleLogin] Existing Supabase session found. Exchanging...");
          exchangeSession(data.session, "stored-session");
        } else {
          console.log("[GoogleLogin] No existing Supabase session.");
        }
      });
    }

    return () => {
      mounted = false;
      listener.subscription.unsubscribe();
    };
  }, []);

  async function loginWithGoogle() {
    console.log("[GoogleLogin] loginWithGoogle clicked");
    if (!isSupabaseConfigured || !supabase) {
      console.error("[GoogleLogin] Supabase not configured. Check VITE_SUPABASE_URL and VITE_SUPABASE_PUBLISHABLE_KEY.");
      setError("Google login is not configured. Check VITE_SUPABASE_URL and VITE_SUPABASE_PUBLISHABLE_KEY.");
      return;
    }
    setLoading(true);
    setError("");

    try {
      console.log("[GoogleLogin] Calling supabase.auth.signInWithOAuth(provider: google)");
      const { error: oauthErr } = await supabase.auth.signInWithOAuth({
        provider: "google",
        options: {
          redirectTo: window.location.origin,
          queryParams: {
            prompt: "select_account",
          },
        },
      });
      if (oauthErr) {
        console.error("[GoogleLogin] signInWithOAuth error:", oauthErr);
        throw oauthErr;
      }
      console.log("[GoogleLogin] signInWithOAuth initiated. Browser should redirect to Google.");
    } catch (err) {
      console.error("[GoogleLogin] Google login failed:", err);
      setError(err.message || "Google login failed.");
      setLoading(false);
    }
  }

  return (
    <div className="google-login">
      <button
        type="button"
        className="primary login-btn google-login-btn"
        onClick={loginWithGoogle}
        disabled={loading || disabled || !isSupabaseConfigured}
        title={
          isSupabaseConfigured
            ? "Sign in with your Google account"
            : "Configure VITE_SUPABASE_URL and VITE_SUPABASE_PUBLISHABLE_KEY to enable Google login"
        }
      >
        {loading ? (
          <>
            <Loader2 size={16} className="spin" /> Connecting with Google...
          </>
        ) : (
          <>
            <GoogleIcon /> Continue with Google
          </>
        )}
      </button>

      {error && (
        <div className="error-banner inline" role="alert">
          <AlertCircle size={16} />
          <span>{error}</span>
        </div>
      )}
    </div>
  );
}
