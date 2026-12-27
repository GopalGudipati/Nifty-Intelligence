import { useState } from "react";
import { useQueries } from "@tanstack/react-query";
import { Action, ApiForm, Async, DataTable, DownloadLink, Field, Muted, Page, Section, SelectField, Stats, TextField } from "@/components/shared";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { api, refresh, useApi, type Json } from "@/lib/api";
import { reloadSession } from "@/lib/auth";
import { dateTime } from "@/lib/format";

const code = { inputMode: "numeric", pattern: "[0-9]{6}", maxLength: 6, required: true, autoComplete: "one-time-code" } as const;

function Security() {
  const mfa = useApi("/api/account/mfa");
  const [setup, setSetup] = useState<{ secret: string; otpauth_uri: string } | null>(null);
  return <>
    <Section title="Password">
      <ApiForm submit="Change password" reset onSubmit={async (v) => { await api.post("/api/account/password", v); await refresh("/api/account/audit-log"); return "Password changed. Other sessions were signed out."; }}
        extra={<Action run={async () => { await api.post("/api/account/revoke-sessions"); return "All other sessions signed out."; }}>Sign out other sessions</Action>}>
        <TextField label="Current password" name="current_password" type="password" required autoComplete="current-password" /><TextField label="New password (at least 8 characters)" name="new_password" type="password" required minLength={8} autoComplete="new-password" />
      </ApiForm>
    </Section>
    <Section title="Two-factor authentication" description="Ask for a code from an authenticator app at login.">
      <Async q={mfa} rows={1}>{(d) => d.enabled ? <>
        <Badge variant="up">Enabled</Badge>
        <ApiForm submit="Turn off" variant="destructive" reset onSubmit={async (v) => { await api.post("/api/account/mfa/disable", v); await refresh("/api/account/mfa"); return "Two-factor authentication is off."; }}>
          <TextField label="Authenticator code" name="code" {...code} /><TextField label="Current password" name="password" type="password" required autoComplete="current-password" />
        </ApiForm>
      </> : setup ? <>
        <p>Add this secret to your authenticator app, then enter the code it shows.</p>
        <code className="w-fit rounded bg-muted px-3 py-2 break-all">{setup.secret}</code>
        <Muted className="break-all">{setup.otpauth_uri}</Muted>
        <ApiForm submit="Turn on" onSubmit={async (v) => { await api.post("/api/account/mfa/enable", v); setSetup(null); await refresh("/api/account/mfa"); return "Two-factor authentication is on."; }}><TextField label="6-digit code" name="code" {...code} /></ApiForm>
      </> : <Action className="w-fit" run={async () => setSetup(await api.post("/api/account/mfa/setup"))}>Set up</Action>}</Async>
    </Section>
    <Section title="Delete account" description="Removes your account and all its data. This cannot be undone.">
      <ApiForm submit="Delete my account" variant="destructive" onSubmit={async (v) => { if (!window.confirm("Delete your account and all its data? This cannot be undone.")) return; await api.del("/api/account", v); await reloadSession(); }}><TextField label="Confirm password" name="password" type="password" required autoComplete="current-password" /></ApiForm>
    </Section>
  </>;
}

function ApiKeys() {
  const q = useApi("/api/account/api-keys");
  const [key, setKey] = useState("");
  return (
    <Section title="API keys" description="Let scripts call the API with an X-API-Key header.">
      <ApiForm submit="Create key" reset onSubmit={async (v) => { setKey((await api.post("/api/account/api-keys", v)).key); await refresh("/api/account/api-keys"); }}><TextField label="Key name" name="name" maxLength={60} required /></ApiForm>
      {key && <Alert variant="warning">Copy this key now. It will not be shown again:<br /><code className="break-all">{key}</code></Alert>}
      <Async q={q}>{(rows) => <DataTable rows={rows} empty="No API keys yet." columns={[
        { head: "Name", cell: (k) => k.name }, { head: "Starts with", cell: (k) => <code>{k.prefix}…</code> }, { head: "Created", cell: (k) => dateTime(k.created_at) }, { head: "Last used", cell: (k) => k.last_used_at ? dateTime(k.last_used_at) : "Never" },
        { head: "", cell: (k) => <Action size="sm" confirm={`Revoke “${k.name}”? Scripts using it stop working.`} run={async () => { await api.del(`/api/account/api-keys/${k.id}`); await refresh("/api/account/api-keys"); return "Key revoked."; }}>Revoke</Action> },
      ]} />}</Async>
    </Section>
  );
}

function Backups() {
  const q = useApi("/api/backups");
  const warning = "A safety backup of the current data is taken first, and you will need to log in again.";
  return (
    <Section title="Backups" actions={<Action run={async () => { const b = await api.post("/api/backups"); await refresh("/api/backups"); return `Saved ${b.name}.`; }}>Back up now</Action>}>
      <Async q={q}>{(rows) => <DataTable rows={rows} rowKey={(b) => b.name} empty="No backups yet." columns={[
        { head: "File", cell: (b) => b.name }, { head: "Size", cell: (b) => `${(b.size_bytes / 1024).toFixed(0)} KB` }, { head: "Created", cell: (b) => dateTime(b.created_at) },
        { head: "", cell: (b) => <span className="flex gap-2"><DownloadLink href={`/api/backups/${encodeURIComponent(b.name)}`}>Download</DownloadLink><Action confirm={`Restore ${b.name}? ${warning}`} run={async () => { await api.post("/api/backups/restore", { name: b.name }); await reloadSession(); }}>Restore</Action></span> },
      ]} />}</Async>
      <ApiForm submit="Restore from file" variant="outline" onSubmit={async (_, form) => { if (!window.confirm(`Restore from this file? ${warning}`)) return; await api.post("/api/backups/restore/upload", new FormData(form)); await reloadSession(); }}><Field label="Database file" className="col-span-2"><Input type="file" name="file" accept=".db" required /></Field></ApiForm>
    </Section>
  );
}

function Workspaces() {
  const q = useApi("/api/workspaces");
  const [token, setToken] = useState("");
  const rows: Json[] = q.data?.workspaces ?? [];
  const details = useQueries({ queries: rows.map((w) => ({ queryKey: [`/api/workspaces/${w.id}`], queryFn: () => api.get(`/api/workspaces/${w.id}`) })) });
  return (
    <Section title="Workspaces" description="Share data with teammates. Viewers read, editors change data, admins invite people.">
      <Async q={q}>{() => <DataTable rows={rows} empty="No workspaces." columns={[{ head: "Workspace", cell: (w) => w.name }, { head: "Your role", cell: (w) => w.role }, { head: "Members", cell: (_, i) => details[i]?.data?.members?.map((m: Json) => `${m.username || m.user_id} (${m.role})`).join(", ") ?? "—" }]} />}</Async>
      <div className="grid gap-6 md:grid-cols-3">
        <ApiForm submit="Create" variant="outline" reset className="grid-cols-1 sm:grid-cols-1 lg:grid-cols-1" onSubmit={async (v) => { await api.post("/api/workspaces", v); await refresh("/api/workspaces"); return `Created ${v.name}.`; }}><TextField label="New workspace" name="name" required /></ApiForm>
        <ApiForm submit="Create invite" variant="outline" className="grid-cols-2 sm:grid-cols-2 lg:grid-cols-2" onSubmit={async (v) => setToken((await api.post(`/api/workspaces/${v.id}/invites`, { role: v.role })).invite.token)}><SelectField label="Invite to" name="id" required options={rows.map((w) => [w.id, w.name])} /><SelectField label="Role" name="role" options={["viewer", "editor", "admin"]} /></ApiForm>
        <ApiForm submit="Join" variant="outline" reset className="grid-cols-1 sm:grid-cols-1 lg:grid-cols-1" onSubmit={async (v) => { await api.post("/api/workspaces/accept", v); await refresh("/api/workspaces"); return "Joined workspace."; }}><TextField label="Invite token" name="token" required /></ApiForm>
      </div>
      {token && <Alert>Send this invite token to your teammate:<br /><code className="break-all">{token}</code></Alert>}
    </Section>
  );
}

function Activity() {
  const q = useApi("/api/account/audit-log?limit=50");
  const chain = useApi("/api/account/audit-chain/verify");
  return (
    <Section title="Activity log">
      {chain.data && <Stats items={[["Log integrity", chain.data.ok ? "Verified" : `Changed at entry ${chain.data.first_bad_id}`]]} />}
      <Async q={q}>{(rows) => <DataTable rows={rows} rowKey={(r, i) => r.id ?? i} empty="No activity yet." columns={[{ head: "Action", cell: (r) => r.action }, { head: "Detail", cell: (r) => r.detail || "—" }, { head: "When", cell: (r) => dateTime(r.created_at) }]} />}</Async>
    </Section>
  );
}

export default function Account() {
  return (
    <Page title="Account">
      <Tabs defaultValue="security">
        <TabsList>{[["security", "Security"], ["keys", "API keys"], ["workspaces", "Workspaces"], ["backups", "Backups"], ["activity", "Activity"]].map(([v, l]) => <TabsTrigger key={v} value={v}>{l}</TabsTrigger>)}</TabsList>
        <TabsContent value="security"><Security /></TabsContent><TabsContent value="keys"><ApiKeys /></TabsContent><TabsContent value="workspaces"><Workspaces /></TabsContent><TabsContent value="backups"><Backups /></TabsContent><TabsContent value="activity"><Activity /></TabsContent>
      </Tabs>
    </Page>
  );
}
