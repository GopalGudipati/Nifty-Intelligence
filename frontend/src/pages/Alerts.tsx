import type { ReactNode } from "react";
import { useRef, useState } from "react";
import { Action, ApiForm, Async, Change, DataTable, DownloadLink, formValues, num, NumField, Page, Section, Select, SelectField, Sym, SymbolField, TextField, type Column, type FormValues, type Option } from "@/components/shared";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { api, refresh, useApi, type Json } from "@/lib/api";
import { money, number } from "@/lib/format";

export const CONDITIONS: Option[] = [["above", "Price above"], ["below", "Price below"], ["trailing", "Trailing stop (drop from peak)"]];
export const alertBody = (v: FormValues) => ({ symbol: v.symbol?.toUpperCase(), condition: v.condition, target_price: num(v.target_price), trailing_pct: num(v.trailing_pct), note: v.note });
export const alertMessage = (a: Json) => a.condition === "trailing" ? `Trailing alert created for ${a.symbol}.` : `Alert created: ${a.symbol} ${a.condition} ${money(a.target_price, a.currency)}.`;

const METRICS: [string, string][] = [["pe", "P/E ratio"], ["target_upside", "Analyst upside %"], ["recommendation", "Analyst rating (1 to 5)"], ["rsi", "RSI(14)"], ["mtf_score", "Timeframe score (-3 to 3)"], ["news_sentiment", "News sentiment (-1 to 1)"], ["iv_percentile", "IV percentile"]];

const State = ({ a }: { a: Json }) => a.triggered_at ? <Badge variant="warning">Triggered</Badge> : a.active ? <Badge variant="up">Watching</Badge> : <Badge variant="outline">Inactive</Badge>;

/** Create form plus list for one alert type. */
function AlertKind({ path, title, description, columns, body, children }: { path: string; title: string; description: ReactNode; columns: Column[]; body: (v: FormValues) => unknown; children: ReactNode }) {
  const q = useApi(path);
  return (
    <Section title={title} description={description}>
      <ApiForm submit="Create alert" onSubmit={async (v) => { await api.post(path, body({ ...v, symbol: v.symbol.trim().toUpperCase() })); await refresh(path); return "Alert created."; }}>
        <SymbolField />{children}
      </ApiForm>
      <Async q={q}>{(rows) => <DataTable rows={rows} empty="No alerts of this type yet." columns={[
        { head: "Symbol", cell: (a) => <Sym s={a.symbol} /> }, ...columns, { head: "Status", cell: (a) => <State a={a} /> },
        { head: "", cell: (a) => <Action size="sm" run={async () => { await api.del(`${path}/${a.id}`); await refresh(path); }}>Delete</Action> },
      ]} />}</Async>
    </Section>
  );
}

function PriceAlerts() {
  const q = useApi("/api/alerts", { every: 10_000 });
  const templates = useApi("/api/alert-templates");
  const box = useRef<HTMLDivElement>(null);
  const [name, setName] = useState("");
  const [template, setTemplate] = useState("");
  const current = () => alertBody(formValues(box.current!.querySelector("form")!));
  return (
    <Section title="Price alerts" description="Fires once when the price crosses your target. Reactivate it to use it again." actions={<DownloadLink href="/api/reports/alerts.csv">Download CSV</DownloadLink>}>
      <div ref={box}>
        <ApiForm submit="Create alert" onSubmit={async (v) => { const a = await api.post("/api/alerts", alertBody(v)); await refresh("/api/alerts"); return alertMessage(a); }}>
          <SymbolField /><SelectField label="Condition" name="condition" options={CONDITIONS} />
          <NumField label="Target price" name="target_price" min={0} /><NumField label="Trailing %" name="trailing_pct" min={0} max={90} placeholder="Trailing only" />
          <TextField label="Note" name="note" maxLength={200} />
        </ApiForm>
      </div>
      <div className="flex flex-wrap items-center gap-2 border-t pt-4">
        <Input aria-label="Template name" placeholder="Template name" className="w-44" value={name} onChange={(e) => setName(e.target.value)} />
        <Action disabled={!name.trim()} run={async () => { const { condition, trailing_pct, note } = current(); await api.post("/api/alert-templates", { name: name.trim(), condition, trailing_pct, note }); setName(""); await refresh("/api/alert-templates"); return "Template saved."; }}>Save form as template</Action>
        {!!templates.data?.length && <>
          <Select aria-label="Templates" className="w-48" value={template} onValue={setTemplate} options={[["", "Templates"], ...templates.data.map((t: Json) => [t.id, `${t.name} (${t.condition})`])]} />
          <Action disabled={!template} run={async () => { const { symbol, target_price } = current(); await api.post(`/api/alert-templates/${template}/apply`, { symbol, target_price }); await refresh("/api/alerts"); return `Alert created for ${symbol}.`; }}>Apply to symbol above</Action>
          <Action disabled={!template} run={async () => { await api.del(`/api/alert-templates/${template}`); setTemplate(""); await refresh("/api/alert-templates"); return "Template deleted."; }}>Delete template</Action>
        </>}
      </div>
      <Async q={q}>{(rows) => <DataTable rows={rows} empty="No price alerts yet." columns={[
        { head: "Symbol", cell: (a) => <Sym s={a.symbol} /> },
        { head: "Condition", cell: (a) => a.condition === "trailing" ? `Trailing ${a.trailing_pct}% (peak ${money(a.peak_price, a.currency)})` : `${a.condition === "above" ? "Above" : "Below"} ${money(a.target_price, a.currency)}` },
        { head: "Current", cell: (a) => money(a.current_price, a.currency) }, { head: "Distance", cell: (a) => <Change value={a.distance_pct} /> },
        { head: "Status", cell: (a) => a.status === "triggered" ? <Badge variant="warning">Triggered{a.triggered_price ? ` at ${money(a.triggered_price, a.currency)}` : ""}</Badge> : <Badge variant={a.status === "watching" ? "up" : "outline"}>{a.status}</Badge> },
        { head: "Note", cell: (a) => a.note || "—" },
        { head: "", cell: (a) => <span className="flex gap-2">
          {a.status === "triggered" && <Action size="sm" run={async () => { await api.patch(`/api/alerts/${a.id}`, { active: true }); await refresh("/api/alerts"); }}>Reactivate</Action>}
          <Action size="sm" run={async () => { await api.del(`/api/alerts/${a.id}`); await refresh("/api/alerts"); }}>Delete</Action>
        </span> },
      ]} />}</Async>
    </Section>
  );
}

function BrowserNotifications() {
  const [permission, setPermission] = useState("Notification" in window ? Notification.permission : "unsupported");
  if (permission !== "default") return null;
  return <Action run={async () => { const p = await Notification.requestPermission(); setPermission(p); return p === "granted" ? "Browser notifications enabled." : undefined; }}>Enable browser notifications</Action>;
}

export default function Alerts() {
  return (
    <Page title="Alerts" actions={<BrowserNotifications />}>
      <Tabs defaultValue="price">
        <TabsList>{[["price", "Price"], ["fundamental", "Fundamental"], ["formula", "Formula"], ["strategy", "Strategy"], ["oi", "Open interest"]].map(([v, l]) => <TabsTrigger key={v} value={v}>{l}</TabsTrigger>)}</TabsList>
        <TabsContent value="price"><PriceAlerts /></TabsContent>
        <TabsContent value="fundamental">
          <AlertKind path="/api/fundamental-alerts" title="Fundamental alerts" description="Watch a valuation, analyst or sentiment figure." body={(v) => ({ ...v, threshold: num(v.threshold) })} columns={[
            { head: "Metric", cell: (a) => METRICS.find(([k]) => k === a.metric)?.[1] ?? a.metric }, { head: "Threshold", cell: (a) => `${a.direction} ${a.threshold}` }, { head: "Last value", cell: (a) => a.last_value ?? "—" },
          ]}>
            <SelectField label="Metric" name="metric" options={METRICS} /><SelectField label="Direction" name="direction" options={[["above", "Crosses above"], ["below", "Crosses below"]]} /><NumField label="Threshold" name="threshold" required />
          </AlertKind>
        </TabsContent>
        <TabsContent value="formula">
          <AlertKind path="/api/formula-alerts" title="Formula alerts" description={<>Fires once when the formula goes above 0. Use close, open, high, low and volume with sma, ema, rsi, highest, lowest, abs, crossover and crossunder. Example: <code>rsi(close, 14) - 70</code></>} body={(v) => v} columns={[
            { head: "Formula", cell: (a) => <code>{a.formula}</code> }, { head: "Last value", cell: (a) => number(a.last_value, 4) },
          ]}>
            <TextField className="col-span-2" label="Formula" name="formula" placeholder="close - sma(close, 50)" required />
          </AlertKind>
        </TabsContent>
        <TabsContent value="strategy">
          <AlertKind path="/api/strategy-alerts" title="Strategy alerts" description="Runs a backtester strategy on new closes and tells you when it would trade." body={(v) => v} columns={[
            { head: "Rules", cell: (a) => <><code>{a.entry_expr}</code>{a.exit_expr && <><br /><code>exit: {a.exit_expr}</code></>}</> }, { head: "Last signal", cell: (a) => a.last_signal ? `${a.last_signal}${a.last_trade_date ? ` (${a.last_trade_date})` : ""}` : "—" },
          ]}>
            <TextField className="col-span-2" label="Entry" name="entry" placeholder="crossover(sma(close,5), sma(close,20))" required /><TextField className="col-span-2" label="Exit (optional)" name="exit" placeholder="crossunder(sma(close,5), sma(close,20))" />
          </AlertKind>
        </TabsContent>
        <TabsContent value="oi">
          <AlertKind path="/api/oi-alerts" title="Open-interest alerts" description="Compares option-chain refreshes. Leave the strike blank to watch the biggest mover." body={(v) => ({ ...v, strike: num(v.strike) ?? null, threshold_pct: num(v.threshold_pct) })} columns={[
            { head: "Contract", cell: (a) => `${a.strike ?? "Any strike"}, ${a.kind}` }, { head: "Threshold", cell: (a) => `${a.direction} ${a.threshold_pct}%` },
          ]}>
            <NumField label="Strike (optional)" name="strike" min={0} /><SelectField label="Type" name="kind" options={[["any", "Call or put"], ["call", "Calls"], ["put", "Puts"]]} />
            <SelectField label="Direction" name="direction" options={[["above", "Rises by"], ["below", "Falls by"]]} /><NumField label="Threshold %" name="threshold_pct" min={0} required />
          </AlertKind>
        </TabsContent>
      </Tabs>
    </Page>
  );
}
