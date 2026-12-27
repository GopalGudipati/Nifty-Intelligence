import { useRef, useState } from "react";
import { backtestQuery, EquityCharts, OptimizerTable, StrategyFields } from "@/components/charts/Backtest";
import { Action, ApiForm, Async, Change, DataTable, DownloadLink, formValues, Muted, Section, Select, Stats, Sym } from "@/components/shared";
import { Canvas } from "@/components/shared/canvas";
import { Button } from "@/components/ui/button";
import { useApi, type Json } from "@/lib/api";
import { drawFrontier, drawMonthlyReturns, drawRiskCurve } from "@/lib/charts/panels";
import { money, pct } from "@/lib/format";
import { groups } from "./Portfolio";

function Risk() {
  const q = useApi("/api/portfolio/risk");
  return <Section title="Risk" description="Assumes you held today's quantities the whole time. Each currency is shown separately."><Async q={q}>{(d) => groups(d).length ? groups(d).map(([c, g]) => <div key={c} className="flex flex-col gap-4">
    <Stats items={[[`${c} volatility, yearly`, pct(g.ann_vol_pct)], ["Max drawdown", pct(g.max_drawdown_pct)], ["Beta vs country", g.beta_vs_country_basket]]} />
    {g.curve?.length > 1 && <><Canvas label={`${c} portfolio value`} deps={[g]} draw={(cv) => drawRiskCurve(cv, g.curve)} /><Canvas label={`${c} monthly returns`} height={140} deps={[g]} draw={(cv) => drawMonthlyReturns(cv, g.curve)} /></>}
  </div>) : <Muted>No holdings to analyse.</Muted>}</Async></Section>;
}

function Optimizer() {
  const [on, setOn] = useState(false);
  const q = useApi(on ? "/api/portfolio/optimize" : null);
  return <Section title="Suggested weights" description="Looks for a better balance of return and volatility using past prices." actions={!on && <Button variant="outline" onClick={() => setOn(true)}>Work out weights</Button>}>
    {on && <Async q={q} rows={6}>{(d) => groups(d).length ? groups(d).map(([c, g]) => <div key={c} className="flex flex-col gap-4">
      <Stats items={[[`${c} current`, `${g.current.expected_return_pct}% return`, `${g.current.vol_pct}% volatility, Sharpe ${g.current.sharpe}`], [`${c} suggested`, `${g.optimized.expected_return_pct}% return`, `${g.optimized.vol_pct}% volatility, Sharpe ${g.optimized.sharpe}`]]} />
      {g.frontier?.length > 0 && <Canvas label="Return against volatility" height={300} deps={[g]} draw={(cv) => drawFrontier(cv, g.frontier, g.current, g.optimized)} />}
      <DataTable rows={g.symbols} rowKey={(s) => s} columns={[{ head: "Symbol", cell: (s) => <Sym s={s} /> }, { head: "Current", cell: (s) => `${(g.current.weights[s] * 100).toFixed(1)}%` }, { head: "Suggested", cell: (s) => `${(g.optimized.weights[s] * 100).toFixed(1)}%` }]} />
    </div>) : <Muted>No holdings.</Muted>}</Async>}
  </Section>;
}

type Study = { kind: "backtest" | "optimize" | "rebalance"; url: string };

function Backtest() {
  const box = useRef<HTMLDivElement>(null);
  const [freq, setFreq] = useState("monthly");
  const [study, setStudy] = useState<Study | null>(null);
  const q = useApi(study?.url ?? null);
  const values = () => formValues(box.current!.querySelector("form")!);
  return <Section title="Portfolio backtest" description="Applies one rule to every holding.">
    <div ref={box}><ApiForm submit="Run backtest" onSubmit={async (v) => setStudy({ kind: "backtest", url: `/api/portfolio/backtest?${backtestQuery(v)}` })} extra={<>
      <Action run={async () => { const v = values(); setStudy({ kind: "optimize", url: `/api/portfolio/backtest/optimize?fee=${v.fee}&strategy=${v.strategy}&slippage=${v.slippage || 0}&sort=${v.optSort}` }); }}>Find best parameters</Action>
      <Select aria-label="Rebalance frequency" className="w-36" options={[["monthly", "Monthly"], ["quarterly", "Quarterly"], ["semiannual", "Twice a year"], ["annual", "Yearly"]]} value={freq} onValue={setFreq} />
      <Action run={async () => { const v = values(); setStudy({ kind: "rebalance", url: `/api/portfolio/rebalance-backtest?freq=${freq}&fee=${v.fee}&slippage=${v.slippage || 0}` }); }}>Test equal-weight rebalancing</Action>
    </>}><StrategyFields /></ApiForm></div>
    {study && <Async q={q} rows={6}>{(d) => groups(d).length ? groups(d).map(([c, g]: [string, Json]) => <div key={c} className="flex flex-col gap-4">
      {study.kind === "optimize" ? <><p className="font-medium">{c}</p><OptimizerTable rows={g.top ?? []} sort={d.sort} /><Muted>{g.warning}</Muted></> : <>
        <Stats items={[[`${c} return`, <Change value={g.total_return_pct} />], ["Buy and hold", <Change value={g.buyhold_return_pct} />], study.kind === "rebalance" ? ["Rebalances", g.n_rebalances] : ["Trades", g.n_trades, g.win_rate_pct != null && `${g.win_rate_pct}% won`], g.max_drawdown_pct != null && ["Max drawdown", pct(g.max_drawdown_pct)], g.sharpe_ratio != null && ["Sharpe / Sortino", `${g.sharpe_ratio} / ${g.sortino_ratio ?? "—"}`]]} />
        {g.equity?.length > 1 && <EquityCharts equity={g.equity} />}
      </>}
    </div>) : <Muted>{study.kind === "rebalance" ? "Needs at least two holdings in one currency." : "No holding has enough history."}</Muted>}</Async>}
  </Section>;
}

function Drift() {
  const q = useApi("/api/portfolio/drift", { every: 60_000 });
  return <Section title="Distance from equal weight" description="Trades that would bring each currency back to equal weights. For reference, not advice." actions={<DownloadLink href="/api/portfolio/rebalance.csv">Download order list</DownloadLink>}><Async q={q}>{(d) => <DataTable rows={groups(d).flatMap(([, g]) => g.holdings)} empty="No holdings." columns={[
    { head: "Symbol", cell: (r) => <Sym s={r.symbol} /> }, { head: "Value", cell: (r) => money(r.value, r.currency) }, { head: "Target", cell: (r) => money(r.target_value, r.currency) }, { head: "Drift", cell: (r) => <Change value={r.drift_pct} /> }, { head: "Suggested trade", cell: (r) => `${r.suggested_trade >= 0 ? "Buy" : "Sell"} ${money(Math.abs(r.suggested_trade), r.currency)}` },
  ]} />}</Async></Section>;
}

export const RiskTab = () => <><Risk /><Drift /><Optimizer /><Backtest /></>;
