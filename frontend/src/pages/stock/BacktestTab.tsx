import { useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { BacktestResult, backtestQuery, OptimizerTable, StrategyFields, WalkForward } from "@/components/charts/Backtest";
import { Action, ApiForm, Async, Change, DataTable, Field, formValues, Muted, Section, Select, TextField, Toolbar, type FormValues } from "@/components/shared";
import { Input } from "@/components/ui/input";
import { api, downloadJson, refresh, useApi, type Json } from "@/lib/api";

const URL_FIELDS = { bt_strategy: "strategy", bt_fast: "fast", bt_slow: "slow", bt_fee: "fee", bt_slippage: "slippage", bt_sort: "optSort" };
const START = { fast: "20", slow: "50", fee: "0.1", strategy: "sma" };

const readJson = async (e: React.ChangeEvent<HTMLInputElement>): Promise<Json> => {
  try { return JSON.parse(await e.target.files![0].text()); } catch { throw new Error("That file is not valid JSON."); } finally { e.target.value = ""; }
};

export function BacktestTab({ symbol }: { symbol: string }) {
  const path = `/api/stocks/${encodeURIComponent(symbol)}`;
  const [params] = useSearchParams();
  const [defaults, setDefaults] = useState<FormValues>(() => ({ ...START, ...Object.fromEntries(Object.entries(URL_FIELDS).filter(([k]) => params.has(k)).map(([k, f]) => [f, params.get(k)!])) }));
  const [version, setVersion] = useState(0);
  const [run, setRun] = useState(`${path}/backtest?${backtestQuery(defaults)}`);
  const [study, setStudy] = useState<{ kind: "optimize" | "walkforward"; url: string } | null>(null);
  const [interval, setInterval] = useState("15m");
  const [notice, setNotice] = useState("");
  const box = useRef<HTMLDivElement>(null);
  const values = () => formValues(box.current!.querySelector("form")!);
  const result = useApi(run, { keep: true });
  const studied = useApi(study?.url ?? null);
  const saved = useApi("/api/backtests");
  const mine: Json[] = (Array.isArray(saved.data) ? saved.data : []).filter((b: Json) => b.symbol === symbol);
  const openStudy = (kind: "optimize" | "walkforward") => { const v = values(); setStudy({ kind, url: `${path}/backtest/${kind}?fee=${v.fee}&strategy=${v.strategy}&slippage=${v.slippage || 0}${kind === "optimize" ? `&sort=${v.optSort}` : "&windows=5"}` }); };
  const importFile = (handle: (doc: Json) => Promise<string>) => (e: React.ChangeEvent<HTMLInputElement>) => {
    readJson(e).then(handle).then(setNotice).catch((err: Error) => setNotice(err.message));
  };

  return <>
    <Section title="Backtest" description="Tests a rule on past prices, trading at the next close and starting from 100. Past results do not predict future ones.">
      <div ref={box} key={version}>
        <ApiForm submit="Run backtest" onSubmit={async (v) => setRun(`${path}/backtest?${backtestQuery(v)}`)} extra={<>
          <Action run={async () => openStudy("optimize")}>Find best parameters</Action>
          <Action run={async () => openStudy("walkforward")}>Walk-forward check</Action>
          <Select aria-label="Intraday interval" className="w-24" options={["5m", "15m", "30m", "60m"]} value={interval} onValue={setInterval} />
          <Action run={async () => setRun(`${path}/backtest/intraday?interval=${interval}&days=5&${backtestQuery(values())}`)}>Run intraday</Action>
        </>}><StrategyFields stock defaults={defaults} /></ApiForm>
      </div>
      <Async q={result} rows={6}>{(bt) => <BacktestResult bt={bt} />}</Async>
      <Muted>Green is the strategy, dashed grey is buy and hold.</Muted>
    </Section>
    {study && <Section title={study.kind === "optimize" ? "Best parameters" : "Walk-forward check"} description={study.kind === "optimize" ? "Ranked on the first half of the data. Trust only those that also held up on the second half." : "Re-picks parameters on past data, then measures them on the following unseen period."}>
      <Async q={studied} rows={6}>{(d) => study.kind === "optimize" ? <><OptimizerTable rows={d.top} sort={d.sort} /><Muted>{d.warning}</Muted></> : <WalkForward d={d} />}</Async>
    </Section>}
    <Section title="Saved runs and strategies">
      <Toolbar>
        <Action run={async () => { await api.post(`${path}/backtest/save`, values()); await refresh("/api/backtests"); return "Run saved."; }}>Save this run</Action>
        <Action run={async () => { const v = values(); const p = new URLSearchParams(Object.entries(URL_FIELDS).map(([k, f]) => [k, v[f] ?? ""])); await navigator.clipboard.writeText(`${location.origin}/stock/${encodeURIComponent(symbol)}?${p}`); return "Link copied."; }}>Copy link</Action>
        <Action run={async () => {
          const v = values();
          downloadJson(await api.post("/api/strategies/export", { name: `${symbol}-${v.strategy}`, entry: v.entry, exit: v.exit, params: { fast: Number(v.fast) || undefined, slow: Number(v.slow) || undefined }, config: { fee_pct: Number(v.fee) || 0, slippage_pct: Number(v.slippage) || 0, exec: v.exec || "close", allow_short: !!v.short, pyramiding: !!v.pyramid } }), `strategy-${symbol}.json`);
        }}>Export strategy</Action>
      </Toolbar>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Import strategy (JSON)"><Input type="file" accept=".json,application/json" onChange={importFile(async (payload) => {
          const d = await api.post("/api/strategies/import", payload), c = d.config ?? {}, p = d.params ?? {};
          setDefaults({ ...START, strategy: "custom", entry: d.entry ?? "", exit: d.exit ?? "", fast: String(p.fast ?? 20), slow: String(p.slow ?? 50), fee: String(c.fee_pct ?? 0.1), slippage: String(c.slippage_pct ?? 0), exec: c.exec ?? "close", short: c.allow_short ? "on" : "", pyramid: c.pyramiding ? "on" : "" });
          setVersion((n) => n + 1);
          return "Strategy loaded into the form.";
        })} /></Field>
        <Field label="Import saved run (JSON)"><Input type="file" accept=".json,application/json" onChange={importFile(async (payload) => { await api.post("/api/backtests/import", payload); await refresh("/api/backtests"); return "Run imported."; })} /></Field>
      </div>
      {notice && <p role="status">{notice}</p>}
      <DataTable rows={mine} empty="No saved runs for this symbol." columns={[
        { head: "Strategy", cell: (b) => `${(b.strategy || "sma").toUpperCase()} ${b.fast}/${b.slow}` }, { head: "Return", cell: (b) => <Change value={b.total_return_pct} /> }, { head: "Win rate", cell: (b) => b.win_rate_pct == null ? "—" : `${b.win_rate_pct}%` }, { head: "Sharpe", cell: (b) => b.sharpe_ratio ?? "—" },
        { head: "", cell: (b) => <span className="flex gap-2"><Action size="sm" run={async () => downloadJson(await api.get(`/api/backtests/${b.id}/export`), `backtest-${symbol}.json`)}>Export</Action><Action size="sm" run={async () => { await api.del(`/api/backtests/${b.id}`); await refresh("/api/backtests"); }}>Delete</Action></span> },
      ]} />
    </Section>
    <Section title="Alert me when a strategy trades" description="Leave blank to use the custom formula above.">
      <ApiForm submit="Watch for signals" className="lg:grid-cols-2" onSubmit={async (v) => { const bt = values(); await api.post("/api/strategy-alerts", { symbol, entry: v.entry || bt.entry || "", exit: v.exit || bt.exit || "" }); await refresh("/api/strategy-alerts"); return `Watching ${symbol} for new signals.`; }}>
        <TextField label="Entry" name="entry" placeholder="crossover(sma(close,5), sma(close,20))" /><TextField label="Exit" name="exit" placeholder="crossunder(sma(close,5), sma(close,20))" />
      </ApiForm>
    </Section>
  </>;
}
