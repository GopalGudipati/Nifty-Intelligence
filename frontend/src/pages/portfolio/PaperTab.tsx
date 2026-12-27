import { useRef } from "react";
import { STRATEGIES } from "@/components/charts/Backtest";
import { Action, ApiForm, Async, Change, DataTable, formValues, num, NumField, Section, SelectField, Stats, Sym, SymbolField, TextField, type StatItem } from "@/components/shared";
import { api, refresh, useApi, type Json } from "@/lib/api";
import { dateTime, money, number, pct } from "@/lib/format";

const reload = () => refresh("/api/paper-trades");

function Journal() {
  const q = useApi("/api/paper-trades");
  const box = useRef<HTMLDivElement>(null);
  const totals = (label: string, by: Json): StatItem[] => Object.entries<number>(by ?? {}).map(([c, v]) => [`${label} (${c})`, <Change value={v} suffix="" />]);
  return <Section title="Paper trades" description="Practise at market prices with no real money. Alerts can record trades automatically; turn that on in Settings.">
    <div ref={box}><ApiForm submit="Record trade" onSubmit={async (v) => { await api.post("/api/paper-trades", { symbol: v.symbol.trim().toUpperCase(), side: v.side, qty: num(v.qty), price: num(v.price), note: v.note }); await reload(); return "Paper trade recorded."; }} extra={
      <Action run={async () => {
        const v = formValues(box.current!.querySelector("form")!);
        const d = await api.post("/api/paper-trades/from-backtest", { symbol: v.symbol.trim().toUpperCase(), strategy: v.strategy, fast: 20, slow: 50, fee: 0.1, slippage: 0, qty: v.qty || 1 });
        await reload();
        return d.action === "none" ? "You already match the strategy." : `Paper ${d.action} recorded.`;
      }}>Follow strategy</Action>
    }>
      <SymbolField /><SelectField label="Side" name="side" options={[["buy", "Buy"], ["sell", "Sell"]]} /><NumField label="Quantity" name="qty" min={0} required /><NumField label="Price (optional)" name="price" min={0} placeholder="Market price" /><TextField label="Note" name="note" />
      <SelectField label="Strategy to follow" name="strategy" options={STRATEGIES.slice(0, 4)} />
    </ApiForm></div>
    <Async q={q}>{(d) => <>
      <Stats items={[...totals("Realized", d.realized_by_currency), ...totals("Unrealized", d.unrealized_by_currency), ...totals("FIFO realized", d.fifo_realized_by_currency)]} />
      <DataTable rows={(d.positions ?? []).filter((p: Json) => p.qty !== 0)} empty="No open paper positions." columns={[{ head: "Position", cell: (p) => <Sym s={p.symbol} /> }, { head: "Quantity", cell: (p) => p.qty }, { head: "Average price", cell: (p) => money(p.avg_price, p.currency) }, { head: "Price", cell: (p) => money(p.current_price, p.currency) }, { head: "Unrealized", cell: (p) => <Change value={p.unrealized_pnl} suffix="" /> }]} />
      <p className="font-medium">History</p>
      <DataTable rows={[...(d.trades ?? [])].reverse()} empty="No paper trades yet." columns={[{ head: "When", cell: (t) => dateTime(t.created_at) }, { head: "Symbol", cell: (t) => <Sym s={t.symbol} /> }, { head: "Side", cell: (t) => t.side }, { head: "Quantity", cell: (t) => t.qty }, { head: "Price", cell: (t) => number(t.price) }, { head: "Source", cell: (t) => t.source }, { head: "Note", cell: (t) => t.note || "—" }, { head: "", cell: (t) => <Action size="sm" run={async () => { await api.del(`/api/paper-trades/${t.id}`); await reload(); }}>Delete</Action> }]} />
    </>}</Async>
  </Section>;
}

function Risk() {
  const risk = useApi("/api/paper-trades/risk?confidence=0.95");
  const stress = useApi("/api/paper-trades/stress");
  return <Section title="Paper portfolio risk" description="Value at risk at 95% confidence, and how set scenarios would affect your positions. These are illustrations, not forecasts.">
    <Async q={risk} quiet>{(d) => <Stats items={[["1-day value at risk", pct(d.var_1d_hist_pct), `modelled ${pct(d.var_1d_param_pct)}`], ["10-day value at risk", pct(d.var_10d_hist_pct)], ["Days within limit", pct(d.var_coverage_pct)], !!d.concentration_warnings?.length && ["Concentrated in", d.concentration_warnings.map((w: Json) => `${w.symbol} ${w.weight_pct}%`).join(", ")], Object.keys(d.betas ?? {}).length > 0 && ["Beta", Object.entries(d.betas).map(([s, b]) => `${s} ${b}`).join(", ")]]} />}</Async>
    <Async q={stress} quiet>{(d) => <DataTable rows={Object.entries<Json>(d.scenarios ?? {}).map(([key, s]) => ({ key, ...s }))} rowKey={(s) => s.key} empty="Add paper trades to run a stress test." columns={[{ head: "Scenario", className: "min-w-64 whitespace-normal", cell: (s) => <><span className="font-medium">{s.scenario?.label ?? s.key}</span><div className="text-muted-foreground">{s.scenario?.rationale}</div></> }, { head: "Impact", cell: (s) => <Change value={s.portfolio_impact_pct} /> }, { head: "Profit/loss", cell: (s) => s.total_pnl }, { head: "Worst position", cell: (s) => s.worst_position ? `${s.worst_position.symbol} (${s.worst_position.pnl})` : "—" }]} />}</Async>
  </Section>;
}

function Share() {
  const q = useApi("/api/share");
  return <Section title="Share links" description="Read-only snapshots of your paper portfolio that expire after 24 hours." actions={<Action run={async () => {
    const d = await api.post("/api/share", { kind: "paper-portfolio", payload: { portfolio: await api.get("/api/paper-trades") }, ttl_hours: 24 });
    await refresh("/api/share");
    const url = `${location.origin}/shared/${d.token}`;
    try { await navigator.clipboard.writeText(url); return "Link created and copied."; } catch { return `Link created: ${url}`; }
  }}>Create link</Action>}><Async q={q}>{(d) => <DataTable rows={d.links ?? []} rowKey={(l) => l.token_id} empty="No share links yet." columns={[{ head: "Type", cell: (l) => l.kind }, { head: "Created", cell: (l) => dateTime(l.created_at) }, { head: "Expires", cell: (l) => dateTime(l.expires_at) }, { head: "", cell: (l) => l.revoked ? "Revoked" : <Action size="sm" run={async () => { await api.del(`/api/share/${encodeURIComponent(l.token_id)}`); await refresh("/api/share"); }}>Revoke</Action> }]} />}</Async></Section>;
}

export const PaperTab = () => <><Journal /><Risk /><Share /></>;
