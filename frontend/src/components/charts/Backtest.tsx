/** Pieces shared by the stock and portfolio backtests. */
import { Change, Check, DataTable, NumField, SelectField, Stats, TextField, type Column, type FormValues, type Option } from "@/components/shared";
import { Canvas } from "@/components/shared/canvas";
import type { Json } from "@/lib/api";
import { qs } from "@/lib/api";
import { drawEquity, drawMonthlyReturns } from "@/lib/charts/panels";
import { pct, signed } from "@/lib/format";

export const STRATEGIES: Option[] = [["sma", "SMA crossover"], ["rsi", "RSI mean reversion"], ["macd", "MACD momentum"], ["bollinger", "Bollinger breakout"], ["custom", "Custom formula"]];
export const RANKS: Option[] = [["return", "Return"], ["sharpe", "Sharpe"], ["sortino", "Sortino"], ["calmar", "Calmar"], ["robust", "Robust (worst half)"]];

export const backtestQuery = (v: FormValues) => qs({
  fast: v.fast, slow: v.slow, fee: v.fee, strategy: v.strategy, slippage: v.slippage || 0, entry: v.entry, exit: v.exit,
  short: v.short ? 1 : 0, pyramid: v.pyramid ? 1 : 0, exec: v.exec || "close", sl: v.sl || 0, tp: v.tp || 0,
  trail: v.trail || 0, limit: v.limit || 0, cps: v.cps || 0, margin: v.margin || 100, borrow: v.borrow || 0,
});

export function StrategyFields({ defaults = {}, stock }: { defaults?: FormValues; stock?: boolean }) {
  const d = defaults;
  return <>
    <SelectField label="Strategy" name="strategy" options={STRATEGIES} defaultValue={d.strategy} />
    <NumField label="Fast period" name="fast" step={1} min={2} max={249} defaultValue={d.fast ?? 20} />
    <NumField label="Slow period" name="slow" step={1} min={3} max={250} defaultValue={d.slow ?? 50} />
    <NumField label="Fee %" name="fee" min={0} max={5} defaultValue={d.fee ?? 0.1} />
    <NumField label="Slippage %" name="slippage" min={0} max={5} defaultValue={d.slippage ?? 0} />
    <SelectField label="Optimizer ranks by" name="optSort" options={RANKS} defaultValue={d.optSort} />
    <details className="col-span-full" open={d.strategy === "custom"}>
      <summary className="cursor-pointer py-1 font-medium">Custom formula and trade rules</summary>
      <div className="mt-3 grid grid-cols-2 items-end gap-3 sm:grid-cols-3 lg:grid-cols-5">
        <TextField className="col-span-full sm:col-span-3 lg:col-span-2" label="Entry" name="entry" placeholder="crossover(sma(close,5), sma(close,20))" defaultValue={d.entry} />
        <TextField className="col-span-full sm:col-span-3 lg:col-span-2" label="Exit" name="exit" placeholder="crossunder(sma(close,5), sma(close,20))" defaultValue={d.exit} />
        <SelectField label="Fill at" name="exec" options={[["close", "Next close"], ["open", "Next open"]]} defaultValue={d.exec} />
        <NumField label="Stop loss %" name="sl" min={0} max={99} /><NumField label="Take profit %" name="tp" min={0} max={99} />
        {stock && <>
          <NumField label="Trailing stop %" name="trail" min={0} max={99} /><NumField label="Limit entry %" name="limit" min={0} max={99} /><NumField label="Commission per share" name="cps" min={0} />
          <NumField label="Margin %" name="margin" min={1} max={100} defaultValue={100} /><NumField label="Borrow % per year" name="borrow" min={0} />
        </>}
        <Check name="short" label="Allow short" defaultChecked={!!d.short} /><Check name="pyramid" label="Pyramid" defaultChecked={!!d.pyramid} />
      </div>
    </details>
  </>;
}

export function BacktestResult({ bt }: { bt: Json }) {
  return <>
    <Stats items={[
      ["Final value (from 100)", bt.final_value], ["Strategy return", <Change value={bt.total_return_pct} />, bt.cagr_pct != null && `${signed(bt.cagr_pct, "%")} a year`], ["Buy and hold", <Change value={bt.buyhold_return_pct} />],
      ["Max drawdown", pct(bt.max_drawdown_pct), `${bt.max_dd_duration_bars} bars`], ["Trades", bt.n_trades, `${bt.exposure_pct}% of time invested`],
      !!bt.closed_trades && ["Win rate", pct(bt.win_rate_pct), `avg win ${bt.avg_win_pct ?? "—"}%, avg loss ${bt.avg_loss_pct ?? "—"}%`],
      bt.sharpe_ratio != null && ["Sharpe / Sortino", `${bt.sharpe_ratio} / ${bt.sortino_ratio ?? "—"}`, bt.cagr_pct != null && bt.max_drawdown_pct < 0 && `Calmar ${(bt.cagr_pct / Math.abs(bt.max_drawdown_pct)).toFixed(2)}`],
      bt.mc_final_p50 != null && ["Shuffled trades, median", bt.mc_final_p50, `5th to 95th percentile: ${bt.mc_final_p5} to ${bt.mc_final_p95}`],
      bt.margin_used != null && ["Peak margin used", bt.margin_used, !!bt.margin_blocked && `${bt.margin_blocked} entries blocked`], bt.borrow_cost > 0 && ["Borrow cost", bt.borrow_cost],
    ]} />
    {bt.equity?.length > 1 && <EquityCharts equity={bt.equity} />}
  </>;
}

export function EquityCharts({ equity }: { equity: Json[] }) {
  const months = new Set(equity.map((p) => p.date?.slice(0, 7))).size;
  return <>
    <Canvas label="Strategy value against buy and hold" deps={[equity]} draw={(c) => drawEquity(c, equity)} />
    {months > 1 && <Canvas label="Monthly returns" height={140} deps={[equity]} draw={(c) => drawMonthlyReturns(c, equity)} />}
  </>;
}

export const paramLabel = (r: Json) => r.period != null && r.oversold != null ? `RSI ${r.period}, ${r.oversold}/${r.overbought}` : r.period != null && r.mult != null ? `Bollinger ${r.period}, ${r.mult}σ` : [r.fast, r.slow, r.signal].filter((x) => x != null).join("/");
const change = (head: string, key: string): Column => ({ head, cell: (r) => <Change value={r[key]} /> });

export function OptimizerTable({ rows, sort }: { rows: Json[]; sort: string }) {
  const metric = sort === "sortino" || sort === "calmar" ? sort : "sharpe";
  return <DataTable rows={rows} rowKey={(r) => paramLabel(r)} columns={[
    { head: "Parameters", cell: paramLabel }, { head: `First half ${metric}`, cell: (r) => r[`train_${metric}`] ?? "—" }, change("First half", "train_return_pct"), change("Second half", "test_return_pct"), change("Whole period", "full_return_pct"),
    { head: "Max drawdown", cell: (r) => pct(r.max_drawdown_pct) },
  ]} />;
}

export function WalkForward({ d }: { d: Json }) {
  const s = d.adaptive_summary ?? {};
  return <>
    <Stats items={[["Mean test return", <Change value={s.mean_test_return_pct} />], ["Median", <Change value={s.median_test_return_pct} />], ["Worst", <Change value={s.worst_test_return_pct} />], ["Positive windows", `${s.positive_windows ?? 0} of ${d.windows_evaluated}`]]} />
    <DataTable rows={d.adaptive_windows ?? []} rowKey={(w) => w.window} columns={[{ head: "Window", cell: (w) => w.window }, { head: "Test period", cell: (w) => `${w.test_start_date} to ${w.test_end_date}` }, { head: "Chosen parameters", cell: (w) => paramLabel(w.chosen) }, change("Training", "train_return_pct"), change("Test", "test_return_pct"), { head: "Test Sharpe", cell: (w) => w.test_sharpe ?? "—" }]} />
    <p className="font-medium">Best fixed parameters on unseen data</p>
    <DataTable rows={d.fixed_top ?? []} rowKey={(r) => paramLabel(r)} columns={[{ head: "Parameters", cell: paramLabel }, change("Mean test", "mean_test_return_pct"), change("Median", "median_test_return_pct"), change("Worst", "worst_test_return_pct"), { head: "Positive windows", cell: (r) => `${r.positive_windows} of ${d.windows_evaluated}` }]} />
    {d.warning && <p className="text-muted-foreground">{d.warning}</p>}
  </>;
}
