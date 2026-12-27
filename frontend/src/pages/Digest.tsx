import { useState } from "react";
import { Action, Async, Change, DataTable, HORIZONS, Muted, Page, Section, Select, Signal, Stats, Sym, type StatItem } from "@/components/shared";
import { Button } from "@/components/ui/button";
import { api, refresh, useApi, type Json } from "@/lib/api";
import { country, dateTime, money, pct, signed } from "@/lib/format";
import { DIVIDEND_COLUMNS } from "./Dividends";
import { EARNINGS_COLUMNS } from "./EarningsCalendar";

const arrow = (a: unknown, b: unknown) => (a == null && b == null ? "—" : `${a ?? "—"} → ${b ?? "—"}`);
const list = (rows: Json[] | undefined, a: string, b: string) => rows?.map((r) => `${r.symbol}: ${r[a]} → ${r[b]}`).join("; ") || "None";

function WeekOverWeek() {
  const q = useApi("/api/digests/compare");
  return (
    <Section title="Week over week" description="Snapshots are also saved every week while the server runs." actions={<Action run={async () => { await api.post("/api/digests/snapshot"); await refresh("/api/digests"); return "Snapshot saved."; }}>Save snapshot now</Action>}>
      <Async q={q}>{(d) => {
        if (!d.current) return <Muted>No snapshots yet. Save one now and another next week to compare them.</Muted>;
        if (!d.previous) return <Muted>One snapshot so far. The comparison appears after the next one.</Muted>;
        const c = d.comparison;
        const changes: StatItem[] = [
          ["Accuracy now", pct(c.accuracy.curr_directional_accuracy_pct)], ["Accuracy change", signed(c.accuracy.delta_pct_points, " pts")], ["Added", c.added.join(", ") || "None"], ["Removed", c.removed.join(", ") || "None"],
          ["Sector leader changes", (c.sector_leaders ?? []).filter((l: Json) => l.prev_symbol !== l.curr_symbol).length], ["Timeframe changes", list(c.mtf_changes, "prev_alignment", "curr_alignment")],
          ["Sentiment swings", list(c.sentiment_changes, "prev_sentiment", "curr_sentiment")], ["IV percentile jumps", list(c.iv_changes, "prev_percentile", "curr_percentile")],
          ["Analyst rating swings", list(c.rec_changes, "prev_recommendation", "curr_recommendation")], ["Analyst upside swings", list(c.upside_changes, "prev_upside_pct", "curr_upside_pct")],
        ];
        return <>
          <Stats items={changes} />
          <DataTable rows={c.watchlist} empty="No symbol appears in both snapshots." columns={[
            { head: "Symbol", cell: (r) => <Sym s={r.symbol} /> }, { head: "Previous 30d", cell: (r) => <Change value={r.prev_change_pct_30d} /> }, { head: "Now 30d", cell: (r) => <Change value={r.curr_change_pct_30d} /> }, { head: "Difference", cell: (r) => <Change value={r.delta_pct_points} suffix="" /> },
            { head: "Signal", cell: (r) => arrow(r.prev_signal, r.curr_signal) }, { head: "IV percentile", cell: (r) => arrow(r.prev_iv_percentile_pct, r.curr_iv_percentile_pct) }, { head: "Sentiment", cell: (r) => arrow(r.prev_news_sentiment, r.curr_news_sentiment) },
          ]} />
        </>;
      }}</Async>
    </Section>
  );
}

export default function Digest() {
  const [horizon, setHorizon] = useState("30");
  const q = useApi(`/api/digest?horizon=${horizon}`, { keep: true });
  const earnings = useApi("/api/earnings/upcoming?days=30");
  const dividends = useApi("/api/dividends/upcoming?days=30");
  return (
    <Page title="Weekly digest" description={q.data && `Generated ${dateTime(q.data.generated_at)}, ${q.data.horizon_days}-day horizon.`} actions={<>
      <Select aria-label="Horizon" className="no-print w-32" options={HORIZONS} value={horizon} onValue={setHorizon} />
      <Button variant="outline" className="no-print" onClick={() => window.print()}>Print or save as PDF</Button>
    </>}>
      <Async q={q} rows={8}>{(d) => <>
        <Section title="Watchlist"><DataTable rows={d.watchlist} empty="No watchlist stocks yet." columns={[
          { head: "Symbol", cell: (r) => <Sym s={r.symbol} /> }, { head: "Price", cell: (r) => money(r.price, r.currency) }, { head: "Today", cell: (r) => <Change value={r.day_change_pct} /> }, { head: "30-day forecast", cell: (r) => <Change value={r.change_pct_30d} /> },
          { head: "Signal", cell: (r) => <Signal value={r.signal} /> }, { head: "Timeframes", cell: (r) => r.mtf_alignment ? `${r.mtf_alignment} (${r.mtf_score})` : "—" }, { head: "News", cell: (r) => r.news_sentiment != null ? `${r.news_sentiment} (${r.news_headlines})` : "—" },
          { head: "ATM IV", cell: (r) => r.atm_iv_pct != null ? `${r.atm_iv_pct}%${r.iv_percentile_pct != null ? ` (${r.iv_percentile_pct}p)` : ""}` : "—" }, { head: "Earnings move", cell: (r) => pct(r.earnings_avg_abs_reaction_pct) }, { head: "Last EPS surprise", cell: (r) => <Change value={r.last_eps_surprise_pct} /> },
          { head: "Analyst rating", cell: (r) => r.analyst_recommendation ?? "—" }, { head: "Upside", cell: (r) => <Change value={r.target_upside_pct} /> }, { head: "Yield", cell: (r) => pct(r.dividend_yield) }, { head: "P/E", cell: (r) => r.pe_ratio ?? "—" },
          { head: "Nearest alert", cell: (r) => r.nearest_alert ? `${r.nearest_alert.condition} ${money(r.nearest_alert.target_price, r.currency)}` : "—" },
        ]} /></Section>
        <Section title="Portfolio forecast">
          <Stats items={Object.values<Json>(d.portfolio_forecast.by_currency ?? {}).map((b) => [`${b.currency} forecast`, money(b.predicted_value, b.currency), <Change value={b.change_pct} />])} />
          <DataTable rows={d.portfolio_forecast.holdings ?? []} empty="No holdings." columns={[
            { head: "Symbol", cell: (h) => <Sym s={h.symbol} /> }, { head: "Quantity", cell: (h) => h.qty }, { head: "Now", cell: (h) => money(h.price, h.currency) }, { head: "Predicted", cell: (h) => money(h.predicted_price, h.currency) },
            { head: "Change", cell: (h) => <Change value={h.change_pct} /> }, { head: "Forecast value", cell: (h) => money(h.predicted_value, h.currency) }, { head: "Signal", cell: (h) => <Signal value={h.signal} /> },
          ]} />
        </Section>
        <Section title="Sector leaders"><DataTable rows={d.sector_leaders ?? []} rowKey={(r) => r.country + r.sector} empty="No sector has enough peers." columns={[
          { head: "Sector", cell: (r) => r.sector }, { head: "Market", cell: (r) => country(r.country) }, { head: "Leader", cell: (r) => <Sym s={r.symbol} /> }, { head: "Company", cell: (r) => r.name },
          { head: "Vs peers", cell: (r) => <Change value={r.relative_change_pct} /> }, { head: "Forecast", cell: (r) => <Change value={r.change_pct} /> }, { head: "Signal", cell: (r) => <Signal value={r.signal} /> },
        ]} /></Section>
        <Section title="Model accuracy"><Stats items={[["Predictions logged", d.accuracy.total], ["Scored", d.accuracy.matured], ["Direction correct", pct(d.accuracy.directional_accuracy_pct)], ["Average error (MAPE)", pct(d.accuracy.mape_pct)]]} /></Section>
      </>}</Async>
      <Section title="Earnings, next 30 days"><Async q={earnings}>{(d) => <DataTable rows={d.upcoming ?? []} empty="None in the next 30 days." columns={EARNINGS_COLUMNS} />}</Async></Section>
      <Section title="Dividends, next 30 days"><Async q={dividends}>{(d) => <DataTable rows={d.upcoming ?? []} empty="None in the next 30 days." columns={DIVIDEND_COLUMNS} />}</Async></Section>
      <WeekOverWeek />
    </Page>
  );
}
