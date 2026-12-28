import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { setTokenProvider, setUnauthorisedHandler } from "../api/client";

// Three modes. "dev" is for working on this machine against the API's AUTH_MODE=dev: the token is just `dev:<name>` and is refused by a production API.
// "local" is a personal install (the Docker image run on your own computer): no passwords, you only pick a name, the token is `local:<name>` and the
// API accepts it only when it was started with AUTH_MODE=local. It is meant for one computer or one trusted network, never for a public host.
// "supabase" uses Supabase Auth with the PUBLIC anon key only (never a service-role key; `make check-key` fails a build that contains one).
export type AuthMode = "dev" | "local" | "supabase";
export const AUTH_MODE: AuthMode = (import.meta.env.VITE_AUTH_MODE as AuthMode | undefined) ?? (import.meta.env.PROD ? "supabase" : "dev");

export interface AuthUser { id: string; label: string }
interface AuthApi {
  mode: AuthMode; user: AuthUser | null; ready: boolean; configError: string | null;
  signInDev: (name: string) => void;
  signIn: (email: string, password: string) => Promise<void>;
  signUp: (email: string, password: string) => Promise<{ needsConfirmation: boolean }>;
  signOut: () => Promise<void>;
}
const Ctx = createContext<AuthApi | null>(null);
export const useAuth = () => { const c = useContext(Ctx); if (!c) throw new Error("useAuth outside AuthProvider"); return c; };

const KEY = "fuelprint.dev-user";
const safeGet = () => { try { return sessionStorage.getItem(KEY); } catch { return null; } };
const safeSet = (v: string | null) => { try { if (v === null) sessionStorage.removeItem(KEY); else sessionStorage.setItem(KEY, v); } catch { /* storage can be blocked */ } };

type SB = import("@supabase/supabase-js").SupabaseClient;

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<AuthUser | null>(null);
  const [ready, setReady] = useState(false);
  const [configError, setConfigError] = useState<string | null>(null);
  const sb = useRef<SB | null>(null);

  const devAllowed = (AUTH_MODE === "dev" && !import.meta.env.PROD) || AUTH_MODE === "local";       // a production build never accepts dev sign-in; a personal install is built to
  useEffect(() => {
    let off = () => {};
    (async () => {
      if (AUTH_MODE === "dev" || AUTH_MODE === "local") {
        if (!devAllowed) setConfigError("Developer sign-in is switched off in a production build. Set VITE_AUTH_MODE=supabase.");
        const n = safeGet();
        if (n && devAllowed) setUser({ id: n, label: n });
        setTokenProvider(async () => { const c = safeGet(); return c ? `${AUTH_MODE}:${c}` : null; });
        setReady(true);
        return;
      }
      const url = import.meta.env.VITE_SUPABASE_URL, key = import.meta.env.VITE_SUPABASE_ANON_KEY;
      if (!url || !key) { setConfigError("Sign-in is not configured yet (the Supabase address or public key is missing)."); setReady(true); return; }
      const { createClient } = await import("@supabase/supabase-js");
      const client = createClient(url, key, { auth: { persistSession: true, autoRefreshToken: true } });
      sb.current = client;
      setTokenProvider(async () => (await client.auth.getSession()).data.session?.access_token ?? null);
      const { data } = await client.auth.getSession();
      const fromSession = (s: typeof data.session) => (s ? { id: s.user.id, label: s.user.email ?? s.user.id } : null);
      setUser(fromSession(data.session));
      const sub = client.auth.onAuthStateChange((_e, s) => setUser(fromSession(s)));
      off = () => sub.data.subscription.unsubscribe();
      setReady(true);
    })();
    return () => off();
  }, [devAllowed]);

  const signOut = useCallback(async () => {
    safeSet(null);
    if (sb.current) await sb.current.auth.signOut();
    setUser(null);
  }, []);
  useEffect(() => { setUnauthorisedHandler(() => { void signOut(); }); }, [signOut]);

  const api = useMemo<AuthApi>(() => ({
    mode: AUTH_MODE, user, ready, configError,
    signInDev: (name) => {
      const n = name.trim().toLowerCase().replace(/[^a-z0-9_-]/g, "").slice(0, 32);
      if (!n || !devAllowed) return;
      safeSet(n); setUser({ id: n, label: n });
    },
    signIn: async (email, password) => {
      if (!sb.current) throw new Error(configError ?? "Sign-in is not ready.");
      const { error } = await sb.current.auth.signInWithPassword({ email, password });
      if (error) throw new Error(error.message);
    },
    signUp: async (email, password) => {
      if (!sb.current) throw new Error(configError ?? "Sign-in is not ready.");
      const { data, error } = await sb.current.auth.signUp({ email, password });
      if (error) throw new Error(error.message);
      return { needsConfirmation: !data.session };
    },
    signOut,
  }), [user, ready, configError, signOut, devAllowed]);
  return <Ctx.Provider value={api}>{children}</Ctx.Provider>;
}
