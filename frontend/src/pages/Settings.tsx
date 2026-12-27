import { useEffect, useRef } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { toast } from "sonner";
import { Action, ApiForm, Async, formValues, HORIZONS, Muted, NumField, Page, Section, SelectField, TextField, Toolbar, type FormValues } from "@/components/shared";
import { api, refresh, useApi, type Json } from "@/lib/api";
import { setTheme } from "@/lib/theme";

function Preferences() {
  const q = useApi("/api/account/settings");
  return (
    <Section title="Preferences">
      <Async q={q} rows={4}>{(s) => (
        <ApiForm submit="Save settings" onSubmit={async (v) => {
          // Blank numbers mean "use the default" and are not a valid value to store.
          if (!v.paper_qty) delete v.paper_qty;
          await api.put("/api/account/settings", v);
          setTheme(v.theme as "dark" | "light");
          await refresh("/api/account/settings");
          return "Settings saved.";
        }}>
          <SelectField label="Theme" name="theme" options={[["dark", "Dark"], ["light", "Light"]]} defaultValue={s.theme ?? "dark"} />
          <SelectField label="Base currency" name="base_currency" options={["USD", "INR"]} defaultValue={s.base_currency} />
          <SelectField label="Alert delivery" name="digest_frequency" options={[["immediate", "Immediate"], ["daily", "Daily digest"], ["off", "Off (in the app only)"]]} defaultValue={s.digest_frequency} />
          <SelectField label="Default horizon" name="default_horizon" options={HORIZONS} defaultValue={s.default_horizon} />
          <SelectField label="Paper-trade from alerts" name="paper_auto_alerts" options={[["0", "Off"], ["1", "On (buy above, sell below)"]]} defaultValue={s.paper_auto_alerts} />
          <NumField label="Paper quantity per alert" name="paper_qty" min={0} placeholder="1" defaultValue={s.paper_qty} />
          <TextField label="Webhook URL" name="webhook_url" type="url" placeholder="https://example.com/hook" defaultValue={s.webhook_url} className="col-span-2" />
          <TextField label="Webhook secret (optional)" name="webhook_secret" type="password" autoComplete="off" defaultValue={s.webhook_secret} />
        </ApiForm>
      )}</Async>
    </Section>
  );
}

const brokerBody = (v: FormValues) => {
  let security_ids: Json = null;
  if (v.security_ids?.trim()) {
    try { security_ids = JSON.parse(v.security_ids); } catch { throw new Error("Security ids must be valid JSON."); }
  }
  return { provider: v.provider, api_key: v.api_key, access_token: v.access_token, client_id: v.client_id, security_ids };
};

function Brokers() {
  const q = useApi("/api/broker-credentials");
  const box = useRef<HTMLDivElement>(null);
  const connected: Json[] = (q.data ?? []).filter((r: Json) => r.configured);
  return (
    <Section title="Broker data" description="Get live quotes through your own broker account. Keys are encrypted and never shown again. Read only: no orders are placed.">
      <div ref={box}>
        <ApiForm submit="Save credentials" onSubmit={async (v, form) => {
          await api.put("/api/broker-credentials", brokerBody(v));
          for (const n of ["api_key", "access_token"]) (form.elements.namedItem(n) as HTMLInputElement).value = "";
          await refresh("/api/broker");
          return "Broker credentials saved.";
        }} extra={<Action run={async () => {
          const v = formValues(box.current!.querySelector("form")!);
          const d = await api.post("/api/broker-credentials/test", { provider: v.provider, symbol: v.test_symbol.toUpperCase() });
          return `Connected: ${d.symbol} is ${d.price}.`;
        }}>Test connection</Action>}>
          <SelectField label="Broker" name="provider" options={[["zerodha", "Zerodha (Kite)"], ["upstox", "Upstox"], ["dhan", "Dhan"], ["alpaca", "Alpaca"]]} />
          <TextField label="API key" name="api_key" type="password" autoComplete="off" /><TextField label="Access token or secret" name="access_token" type="password" autoComplete="off" />
          <TextField label="Client id (Dhan)" name="client_id" /><TextField label="Security ids (Dhan)" name="security_ids" placeholder='{"RELIANCE": 1333}' /><TextField label="Test symbol" name="test_symbol" defaultValue="RELIANCE" />
        </ApiForm>
      </div>
      <Muted>{connected.length ? `Connected: ${connected.map((r) => `${r.provider} (${r.api_key_masked || "configured"})`).join(", ")}` : "No broker connected."}</Muted>
    </Section>
  );
}

function Upstox() {
  const q = useApi("/api/brokers/upstox/status");
  const [params, setParams] = useSearchParams();
  const result = params.get("upstox");
  useEffect(() => {
    if (!result) return;
    if (result === "connected") toast.success("Upstox connected.");
    else toast.error(result === "cancelled" ? "Upstox login cancelled." : "Upstox connection failed. Try again.");
    setParams({}, { replace: true });
  }, [result, setParams]);
  return (
    <Section title="Upstox" description={<>Sign in through Upstox. Access expires daily at 3:30 AM IST. Used by the <Link className="underline underline-offset-4" to="/indices/options">index option chains</Link>.</>}>
      <Async q={q} rows={1}>{(d) => <Toolbar>
        <Action disabled={!d.oauth_available} run={async () => {
          const url = new URL((await api.get("/api/brokers/upstox/connect")).url);
          if (url.origin !== "https://api.upstox.com") throw new Error("Unexpected login address.");
          window.location.assign(url.href);
        }}>{d.connected ? "Reconnect" : "Connect"}</Action>
        <Action disabled={!d.configured} run={async () => { await api.post("/api/brokers/upstox/disconnect"); await refresh("/api/broker"); return "Upstox disconnected."; }}>Disconnect</Action>
        <Muted>{d.expired ? "Access expired. Reconnect." : d.connected ? "Connected." : "Not connected."}{!d.oauth_available && " Upstox login is not configured on the server; you can still enter a token above."}{d.expires_at && ` Expires ${d.expires_at}.`}</Muted>
      </Toolbar>}</Async>
    </Section>
  );
}

const keyBytes = (b64: string) => {
  const raw = atob((b64 + "=".repeat((4 - (b64.length % 4)) % 4)).replace(/-/g, "+").replace(/_/g, "/"));
  return Uint8Array.from(raw, (c) => c.charCodeAt(0));
};

function WebPush() {
  return (
    <Section title="Push notifications" description="Get immediate alerts on this device, even when the site is closed.">
      <Action className="w-fit" run={async () => {
        if (!("serviceWorker" in navigator) || !("PushManager" in window)) throw new Error("This browser does not support push notifications.");
        const registration = await navigator.serviceWorker.getRegistration();
        if (!registration) throw new Error("Push works in the production build only (npm run build).");
        if ((await Notification.requestPermission()) !== "granted") throw new Error("Notifications are blocked for this site.");
        const { public_key } = await api.get("/api/push/vapid-public-key");
        const subscription = await registration.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: keyBytes(public_key) });
        await api.post("/api/push/subscribe", { subscription: subscription.toJSON() });
        return "Push notifications enabled.";
      }}>Enable push notifications</Action>
    </Section>
  );
}

export default function Settings() {
  return <Page title="Settings"><Preferences /><Brokers /><Upstox /><WebPush /></Page>;
}
