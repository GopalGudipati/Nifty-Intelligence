import { useEffect, useState } from "react";
import { Link, Navigate, useSearchParams } from "react-router-dom";
import { TextField } from "@/components/shared";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { ApiError } from "@/lib/api";
import { login, register, useSession } from "@/lib/auth";

/** Only same-site paths are accepted as a return address. */
const safeNext = (next: string | null) => (next && /^\/(?![/\\])[^\\\s]*$/.test(next) ? next : "/");

export function AuthPage({ mode }: { mode: "login" | "register" }) {
  const isLogin = mode === "login";
  const [params] = useSearchParams();
  const { data: session, error: sessionError } = useSession();
  const [form, setForm] = useState({ username: "", password: "", totp: "" });
  const [mfa, setMfa] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const next = safeNext(params.get("next"));
  const query = next === "/" ? "" : `?next=${encodeURIComponent(next)}`;

  useEffect(() => { document.title = `${isLogin ? "Log in" : "Create account"} · Stock Tracker`; setError(""); }, [isLogin]);
  if (session?.authenticated) return <Navigate to={next} replace />;

  const bind = (name: keyof typeof form) => ({ name, value: form[name], onChange: (e: React.ChangeEvent<HTMLInputElement>) => setForm({ ...form, [name]: e.target.value }) });

  return (
    <main className="grid min-h-dvh place-items-center px-4 py-10">
      <div className="w-full max-w-sm space-y-6">
        <div className="flex items-center justify-center gap-2 text-lg font-semibold"><img src="/icon.svg" alt="" className="size-7 rounded" /> Stock Tracker</div>
        <Card>
          <CardHeader><CardTitle>{isLogin ? "Log in" : "Create account"}</CardTitle></CardHeader>
          <CardContent>
            <form className="flex flex-col gap-4" onSubmit={async (e) => {
              e.preventDefault();
              setBusy(true);
              setError("");
              try {
                if (isLogin) await login({ username: form.username, password: form.password, totp: form.totp || undefined });
                else await register({ username: form.username, password: form.password });
              } catch (err) {
                const needsCode = err instanceof ApiError && !!err.body?.mfa_required;
                if (needsCode) setMfa(true);
                // The first request for a code is a prompt, not a mistake.
                if (!needsCode || mfa) setError(err instanceof Error ? err.message : "Could not sign in.");
              } finally { setBusy(false); }
            }}>
              {(error || sessionError) && <Alert variant="destructive">{error || sessionError?.message}</Alert>}
              <TextField label="Username" autoComplete="username" required autoFocus {...bind("username")} />
              <TextField label={isLogin ? "Password" : "Password (at least 8 characters)"} type="password" required minLength={isLogin ? undefined : 8}
                autoComplete={isLogin ? "current-password" : "new-password"} {...bind("password")} />
              {mfa && isLogin && <TextField label="6-digit code from your authenticator app" inputMode="numeric" pattern="[0-9]{6}" maxLength={6} required autoFocus autoComplete="one-time-code" {...bind("totp")} />}
              <Button type="submit" disabled={busy}>{busy ? "Please wait…" : isLogin ? "Log in" : "Create account"}</Button>
              {isLogin && session?.oauth_providers.map((p) => (
                <Button key={p} asChild variant="outline"><a href={`/oauth/${p}/login?next=${encodeURIComponent(next)}`}>Continue with {p}</a></Button>
              ))}
            </form>
          </CardContent>
        </Card>
        <p className="text-center text-muted-foreground">
          {isLogin ? "No account? " : "Already registered? "}
          <Link className="text-foreground underline underline-offset-4" to={(isLogin ? "/register" : "/login") + query}>{isLogin ? "Create one" : "Log in"}</Link>
        </p>
      </div>
    </main>
  );
}
