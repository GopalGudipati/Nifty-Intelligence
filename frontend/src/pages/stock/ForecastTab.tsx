import type { UseQueryResult } from "@tanstack/react-query";
import { Async, Change, DataTable, Muted, Section, Signal, Stats } from "@/components/shared";
import { Canvas } from "@/components/shared/canvas";
import { useApi, type Json } from "@/lib/api";
import { drawPredHistory } from "@/lib/charts/panels";
import { money, pct, signed } from "@/lib/format";

function Drivers({ d }: { d: Json }) {
  const items: Json[] = d?.items ?? [];
  if (!items.length) return null;
  const max = Math.max(...items.map((i) => Math.abs(i.contribution_pct || 0)), 0.01);
  return (
    <Section title="What drives the forecast" description={`Parts add up to the ${d.horizon_days}-day change of ${signed(d.total_change_pct, "%")}. This describes the number; it is not a separate model.`}>
      <ul className="space-y-2">
        {items.map((i, n) => {
          const v = i.contribution_pct || 0, width = `${(Math.abs(v) / max) * 50}%`;
          return (
            <li key={n} className="grid grid-cols-[7rem_1fr_4.5rem] items-center gap-3">
              <span className="truncate" title={i.value == null ? undefined : String(i.value)}>{i.name}</span>
              <span className="relative h-3 rounded-sm bg-muted"><span className={`absolute inset-y-0 rounded-sm ${v >= 0 ? "left-1/2 bg-up" : "right-1/2 bg-down"}`} style={{ width }} /><span className="absolute inset-y-0 left-1/2 w-px bg-border" /></span>
              <span className="text-right tabular-nums"><Change value={v} /></span>
            </li>
          );
        })}
      </ul>
    </Section>
  );
}

function Events({ p }: { p: Json }) {
  const { earnings: e, dividend: d, earnings_move: m, options_implied: o, currency: c } = p;
  const lines = [
    e?.post_earnings_window && `Reported ${e.last_date} (${e.days_since} days ago${e.last_surprise_pct != null ? `, surprise ${signed(e.last_surprise_pct, "%")}` : ""}). Ranges are ${e.widening_factor}× wider for earnings risk.`,
    e?.next_date && `Next earnings ${e.next_date}, in ${e.days_to} days${e.eps_estimate != null ? `, EPS estimate ${e.eps_estimate}` : ""}${e.avg_abs_surprise_pct != null ? `, usual surprise ±${e.avg_abs_surprise_pct}%` : ""}.${e.crosses_horizon?.["30"] ? " This falls inside the 30-day forecast, so its range is wider." : ""}`,
    m && `Expected earnings-day move ±${money(m.expected_move, c)}, based on ${m.events} past events averaging ${m.avg_abs_reaction_pct}%.`,
    d?.ex_date && `Ex-dividend ${d.ex_date}, in ${d.days_to_ex} days${d.dividend_rate != null ? `, rate ${money(d.dividend_rate, c)}` : ""}${d.payment_date ? `, paid ${d.payment_date}` : ""}.`,
    o && `Options imply a move of ±${o.implied_move_pct}% by ${o.expiry}${o.atm_iv_pct != null ? `, ATM IV ${o.atm_iv_pct}%` : ""}${o.iv_rv_ratio != null ? ` (${o.iv_rv_ratio}× realized volatility)` : ""}${o.put_call_oi_ratio != null ? `, put/call ratio ${o.put_call_oi_ratio}` : ""}.`,
    o?.term_structure?.length > 1 && `IV by expiry: ${o.term_structure.map((t: Json) => `${t.days}d ${t.atm_iv_pct}%`).join(", ")}.`,
  ].filter(Boolean);
  return lines.length ? <Section title="Events that affect the range"><ul className="list-disc space-y-1 pl-5">{lines.map((l, i) => <li key={i}>{l}</li>)}</ul></Section> : null;
}

function TrackRecord({ symbol }: { symbol: string }) {
  const path = `/api/stocks/${encodeURIComponent(symbol)}`;
  const history = useApi(`${path}/prediction-history?horizon=30`);
  const models = useApi(`${path}/model-accuracy`);
  const cal = useApi(`${path}/interval-calibration`);
  const ranked = Object.entries<Json>(models.data?.models ?? {}).map(([name, m]) => ({ name, v: m.overall?.directional_accuracy_pct })).filter((m) => m.v != null).sort((a, b) => b.v - a.v);
  const cov = cal.data?.by_horizon?.["30"];
  return (
    <Section title="Track record for this symbol" description="Past 30-day forecasts, as predicted change. Green points were made live.">
      <Async q={history} rows={3} quiet>{(d) => d.history?.length > 1 ? <Canvas label="Forecast history" height={180} deps={[d]} draw={(c) => drawPredHistory(c, d.history)} /> : <Muted>Not enough past forecasts to chart yet.</Muted>}</Async>
      <Stats items={[
        ranked.length > 0 && ["Best model", ranked[0].name, `${ranked[0].v}% correct direction`], ranked.length > 1 && ["Weakest model", ranked.at(-1)!.name, `${ranked.at(-1)!.v}% correct direction`],
        cov?.coverage_pct != null && ["Price landed in 30-day range", pct(cov.coverage_pct), `target 80%, ${cov.n} tests`],
      ]} />
    </Section>
  );
}

function Narrative({ symbol }: { symbol: string }) {
  const q = useApi(`/api/stocks/${encodeURIComponent(symbol)}/narrative`);
  return <Section title="In words"><Async q={q} rows={2} quiet>{(d) => <><p className="max-w-[72ch] leading-relaxed">{d.narrative}</p><Muted>Source: {d.llm_enabled ? "local language model" : "template"}{d.fallback_reason && ` (${d.fallback_reason})`}</Muted></>}</Async></Section>;
}

export function ForecastTab({ symbol, q }: { symbol: string; q: UseQueryResult<Json, Error> }) {
  return <>
    <Async q={q} rows={6}>{(p) => {
      const i = p.indicators, bt = p.backtest.ensemble, c = p.currency, rel = p.sector_relative;
      return <>
        <Section title="Price forecast" description={`${p.method ?? ""} ${p.disclaimer ?? ""}`}>
          <Stats items={[["Signal, 30 days", <Signal value={p.signal} />], ["Confidence", p.confidence], ["Past direction correct", pct(bt.directional_accuracy_pct), `typical error ${bt.rmse_pct}%`], ["Models agreeing", pct(p.model_agreement_pct)],
            rel && [`Vs ${rel.sector} peers`, <Change value={rel.by_horizon["30"].relative_change_pct} />, `${rel.signal_30d}, ${rel.peers.length} peers`]]} />
          <DataTable rows={p.predictions} rowKey={(r) => r.horizon_days} columns={[{ head: "Horizon", cell: (r) => `${r.horizon_days}d` }, { head: "Predicted", cell: (r) => money(r.predicted_price, c) }, { head: "Change", cell: (r) => <Change value={r.change_pct} /> }, { head: "80% range", cell: (r) => `${money(r.low, c)} – ${money(r.high, c)}` }, { head: "Signal", cell: (r) => <Signal value={p.signals[String(r.horizon_days)]} /> }]} />
        </Section>
        <Section title="Indicators"><Stats items={[["RSI(14)", i.rsi_14], ["SMA 50", money(i.sma_50, c)], ["SMA 200", money(i.sma_200, c)], ["Trend", i.trend, `${i.trend_strength_label} (${i.trend_strength})`], ["Volatility, yearly", pct(i.volatility_30d_annualized_pct), `${i.volatility_regime}, percentile ${i.volatility_percentile}`],
          ["52-week range", `${money(i.low_52w, c)} – ${money(i.high_52w, c)}`, `${signed(i.pct_from_52w_high, "%")} from high`], p.beta_vs_country && ["Beta vs country", p.beta_vs_country.beta, p.beta_vs_country.correlation != null && `correlation ${p.beta_vs_country.correlation}`], p.multi_timeframe && ["Timeframes", p.multi_timeframe.alignment, `score ${p.multi_timeframe.score}`]]} /></Section>
        <Drivers d={p.drivers} />
        <Events p={p} />
      </>;
    }}</Async>
    <Narrative symbol={symbol} />
    <TrackRecord symbol={symbol} />
  </>;
}
