import { useState, type FormEvent } from "react";
import { Navigate, useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../auth/AuthProvider";

export function SignIn() {
  const auth = useAuth();
  const nav = useNavigate();
  const loc = useLocation() as { state?: { from?: string } };
  const to = loc.state?.from ?? "/vehicles";
  const [tab, setTab] = useState<"in" | "up">("in");
  const [name, setName] = useState(""), [email, setEmail] = useState(""), [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false), [error, setError] = useState<string | null>(null), [note, setNote] = useState<string | null>(null);
  if (auth.user) return <Navigate to={to} replace />;

  async function submit(e: FormEvent) {
    e.preventDefault(); setError(null); setNote(null); setBusy(true);
    try {
      if (auth.mode === "dev" || auth.mode === "local") { auth.signInDev(name); nav(to, { replace: true }); return; }
      if (tab === "in") { await auth.signIn(email, password); nav(to, { replace: true }); }
      else {
        const r = await auth.signUp(email, password);
        if (r.needsConfirmation) setNote("Check your email and follow the link to confirm, then sign in."); else nav(to, { replace: true });
      }
    } catch (err) { setError(err instanceof Error ? err.message : "Sign-in failed."); }
    finally { setBusy(false); }
  }

  return (
    <main id="main">
      <div className="form-card">
        <h1 style={{ fontSize: "2rem" }}>{auth.mode === "dev" ? "Developer sign-in" : auth.mode === "local" ? "Who is driving?" : tab === "in" ? "Sign in" : "Create account"}</h1>
        {auth.configError && <div className="panel notice" role="alert"><p>{auth.configError}</p></div>}
        {auth.mode === "supabase" && (
          <div className="tabs" role="tablist" aria-label="Sign in or create an account">
            <button role="tab" aria-selected={tab === "in"} onClick={() => setTab("in")}>Sign in</button>
            <button role="tab" aria-selected={tab === "up"} onClick={() => setTab("up")}>Create account</button>
          </div>
        )}
        <form onSubmit={submit} noValidate={false}>
          {auth.mode === "local" ? (
            <>
              <p className="dim small">This copy of Fuelprint runs on this computer and has no passwords. Type a name so your cars and reports stay separate from other people who use this copy. Anyone who can open this page can use any name, so keep it on your own computer or a network you trust.</p>
              <label htmlFor="local-name">Your name</label>
              <input id="local-name" value={name} onChange={(e) => setName(e.target.value)} autoComplete="off" required maxLength={32} />
              <p className="hint">Letters, numbers, - and _ are kept. Use the same name next time to see your cars again.</p>
            </>
          ) : auth.mode === "dev" ? (
            <>
              <p className="dim small">Local development only: pick any name. It is sent as a test token that only a local server in developer mode accepts.</p>
              <label htmlFor="dev-name">Test user name</label>
              <input id="dev-name" value={name} onChange={(e) => setName(e.target.value)} autoComplete="off" required maxLength={32} />
            </>
          ) : (
            <>
              <label htmlFor="email">Email</label>
              <input id="email" type="email" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" required />
              <label htmlFor="password">Password</label>
              <input id="password" type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete={tab === "in" ? "current-password" : "new-password"} required minLength={8} />
              {tab === "up" && <p className="hint">At least 8 characters.</p>}
            </>
          )}
          {error && <p className="field-error" role="alert">{error}</p>}
          {note && <p role="status" className="dim">{note}</p>}
          <p style={{ marginTop: 20 }}><button className="btn" type="submit" disabled={busy || !!auth.configError}>{busy ? "Please wait…" : auth.mode === "dev" || auth.mode === "local" ? "Continue" : tab === "in" ? "Sign in" : "Create account"}</button></p>
        </form>
      </div>
    </main>
  );
}
