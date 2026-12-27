import { useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Action, ApiForm, Async, Change, Check, DataTable, DownloadLink, formValues, NumField, Page, Section, Select, SelectField, Signal, Sym, TextField, type Column, type Option } from "@/components/shared";
import { Input } from "@/components/ui/input";
import { api, qs, refresh, useApi, type Json } from "@/lib/api";
import { country, money, moneyCompact, pct, plural } from "@/lib/format";

const SORTS: Option[] = [["change_pct", "Predicted %"], ["day_change_pct", "Day %"], ["rsi_14", "RSI"], ["price", "Price"], ["market_cap", "Market cap"], ["pe_ratio", "P/E"], ["sector_relative_change_pct", "Vs sector %"], ["trend_strength", "Trend strength"], ["target_upside_pct", "Analyst upside %"], ["pct_from_52w_high", "% from 52w high"], ["news_sentiment", "News sentiment"], ["atm_iv_pct", "ATM IV %"], ["iv_percentile_pct", "IV percentile"], ["earnings_avg_abs_reaction_pct", "Earnings |move| %"], ["earnings_avg_drift5_pct", "Earnings 5d drift %"], ["last_eps_surprise_pct", "Last EPS surprise %"], ["recommendation_mean", "Analyst recommendation"], ["eps_surprise_streak", "EPS surprise streak"], ["days_to_earnings", "Earnings soonest"], ["days_to_ex_dividend", "Ex-dividend soonest"], ["dividend_yield", "Dividend yield"], ["pe_percentile", "P/E percentile"], ["beta_vs_country", "Beta vs country basket"], ["volatility_percentile", "Volatility percentile"], ["analyst_count", "Analyst count"], ["mtf_score", "MTF score"], ["volatility_30d_annualized_pct", "Volatility 30d %"], ["return_on_equity_pct", "ROE %"], ["debt_to_equity", "Debt/Equity"], ["revenue_growth_pct", "Revenue growth %"], ["target_revision_pct", "Analyst target revision %"]];
const SECTORS = ["Technology", "Finance", "Consumer", "Energy", "Automotive", "Healthcare", "Conglomerate", "Metals", "Crypto", "Forex", "Futures", "Indices"];
const MAIN: [string, string, Option[]][] = [
  ["market", "Market", [["ALL", "All markets"], ["US", "United States"], ["IN", "India (NSE)"]]],
  ["horizon", "Forecast horizon", [["30", "30 days"], ["1", "1 day"], ["7", "7 days"], ["90", "90 days"]]],
  ["signal", "Signal", [["any", "Any"], ["bullish", "Bullish"], ["bearish", "Bearish"], ["neutral", "Neutral"]]],
  ["sector", "Sector", [["any", "Any"], ...SECTORS]],
  ["confidence", "Confidence", [["any", "Any"], ["high", "High"], ["medium", "Medium"], ["low", "Low"]]],
  ["trend", "Trend", [["any", "Any"], ["uptrend", "Uptrend"], ["downtrend", "Downtrend"], ["sideways / mixed", "Sideways"]]],
  ["sort", "Sort by", SORTS],
  ["order", "Order", [["desc", "High to low"], ["asc", "Low to high"]]],
];
const MORE: [string, string, Option[]][] = [
  ["relative_signal", "Against sector", [["any", "Any"], ["outperform", "Outperform peers"], ["underperform", "Underperform peers"], ["neutral", "Neutral"], ["inconclusive", "Inconclusive"]]],
  ["mtf", "Timeframe alignment", [["any", "Any"], ["aligned_bullish", "Aligned bullish"], ["aligned_bearish", "Aligned bearish"], ["divergent", "Divergent"], ["mixed", "Mixed"]]],
  ["vol_regime", "Volatility", [["any", "Any"], ["low", "Low"], ["normal", "Normal"], ["elevated", "Elevated"], ["high", "High"]]],
];
const NUMBERS: [string, string, string?][] = [
  ["min_rsi", "RSI at least", "0"], ["max_rsi", "RSI at most", "100"], ["min_change_pct", "Predicted % at least"], ["max_change_pct", "Predicted % at most"],
  ["min_market_cap", "Market cap at least", "1e11"], ["max_market_cap", "Market cap at most"], ["min_pe", "P/E at least"], ["max_pe", "P/E at most"],
  ["earnings_within_days", "Earnings within (days)"], ["min_dividend_yield", "Dividend yield % at least"], ["ex_dividend_within_days", "Ex-dividend within (days)"], ["min_target_upside_pct", "Analyst upside % at least"],
  ["max_recommendation_mean", "Analyst rating at most", "1 = strong buy"], ["min_analysts", "Analysts at least"], ["min_roe_pct", "ROE % at least", "15"], ["max_debt_to_equity", "Debt/equity at most", "100"],
  ["min_revenue_growth_pct", "Revenue growth % at least", "10"], ["min_news_sentiment", "News sentiment at least", "-1 to 1"], ["min_earnings_reaction_pct", "Earnings move % at least"], ["min_iv_percentile", "IV percentile at least", "0 to 100"],
  ["min_last_eps_surprise_pct", "Last EPS surprise % at least"], ["min_surprise_streak", "Surprise streak at least", "2"],
];

const FAST: Column[] = [
  { head: "Symbol", cell: (r) => <Sym s={r.symbol} /> }, { head: "Company", cell: (r) => <span className="block max-w-52 truncate">{r.name}</span> }, { head: "Sector", cell: (r) => r.sector },
  { head: "Market", cell: (r) => country(r.country) }, { head: "Price", cell: (r) => money(r.price, r.currency) }, { head: "Day", cell: (r) => <Change value={r.change_pct} /> },
];
const streak = (n: number) => (n >= 2 ? ` (${n} beats)` : n <= -2 ? ` (${-n} misses)` : "");
const FULL: Column[] = [
  ...FAST.slice(0, 5), { head: "Predicted", cell: (r) => money(r.predicted_price, r.currency) }, { head: "Day", cell: (r) => <Change value={r.day_change_pct} /> }, { head: "Predicted %", cell: (r) => <Change value={r.change_pct} /> },
  { head: "Signal", cell: (r) => <Signal value={r.signal} /> }, { head: "RSI", cell: (r) => r.rsi_14 }, { head: "Trend", cell: (r) => r.trend }, { head: "Confidence", cell: (r) => r.confidence },
  { head: "Market cap", cell: (r) => moneyCompact(r.market_cap, r.currency) }, { head: "P/E", cell: (r) => r.pe_ratio ?? "—" }, { head: "Vs sector", cell: (r) => <Change value={r.sector_relative_change_pct} /> },
  { head: "Earnings", cell: (r) => r.days_to_earnings == null ? "—" : `${r.days_to_earnings}d (${r.next_earnings_date})` }, { head: "ATM IV", cell: (r) => pct(r.atm_iv_pct) },
  { head: "Earnings move", cell: (r) => r.earnings_avg_abs_reaction_pct == null ? "—" : `${r.earnings_avg_abs_reaction_pct}%${streak(r.eps_surprise_streak)}` },
  { head: "Analyst rating", cell: (r) => r.recommendation_mean == null ? "—" : `${r.recommendation_mean}${r.analyst_count != null ? ` (${r.analyst_count})` : ""}` },
];

/** Drops "any" and blanks so links and saved presets stay short. */
const clean = (v: Record<string, unknown>) => Object.fromEntries(Object.entries(v).filter(([, x]) => x !== "" && x !== "any" && x != null)) as Record<string, string>;

export default function Screener() {
  const [params, setParams] = useSearchParams();
  const active = Object.fromEntries(params) as Record<string, string>;
  // Forecasting all markets takes many minutes on a cold server, so start with one.
  if (!params.size) active.market = "US";
  const query = new URLSearchParams(active).toString();
  const formBox = useRef<HTMLDivElement>(null);
  const [name, setName] = useState("");
  const [preset, setPreset] = useState("");
  const [warming, setWarming] = useState(false);
  const results = useApi(`/api/screener?${query}`);
  const presets = useApi("/api/screener/presets");
  const warm = useApi("/api/screener/warm/status", { every: warming ? 2000 : undefined });
  useEffect(() => { if (warm.data) setWarming(!!warm.data.running); }, [warm.data]);
  const current = () => { const v = formValues(formBox.current!.querySelector("form")!); if (v.fast) v.fast = "1"; return clean(v); };
  const moreOpen = [...MORE, ...NUMBERS].some(([k]) => active[k]) || !!active.dsl;

  return (
    <Page title="Screener" description="Filter stocks by forecast, trend, valuation and analyst data."
      actions={<DownloadLink href={`/api/screener?${qs({ ...active, format: "csv" })}`}>Export CSV</DownloadLink>}>
      <Section title="Filters">
        {/* Remounted when the URL changes so presets and shared links fill the form. */}
        <div ref={formBox} key={query}>
          <ApiForm submit="Run screener" onSubmit={async () => setParams(current())} extra={<Check name="fast" label="Fast mode (quotes only)" defaultChecked={!!active.fast} />}>
            {MAIN.map(([k, label, options]) => <SelectField key={k} name={k} label={label} options={options} defaultValue={active[k]} />)}
            <details open={moreOpen} className="col-span-full">
              <summary className="cursor-pointer py-1 font-medium">More filters</summary>
              <div className="mt-3 grid grid-cols-2 items-end gap-3 sm:grid-cols-3 lg:grid-cols-5">
                {MORE.map(([k, label, options]) => <SelectField key={k} name={k} label={label} options={options} defaultValue={active[k]} />)}
                {NUMBERS.map(([k, label, hint]) => <NumField key={k} name={k} label={label} placeholder={hint ?? "any"} defaultValue={active[k]} />)}
                <TextField className="col-span-full" name="dsl" label="Custom rule" placeholder="return_on_equity_pct > 15 AND pe_ratio < 20" defaultValue={active.dsl} />
              </div>
            </details>
          </ApiForm>
        </div>
        <div className="flex flex-wrap items-center gap-2 border-t pt-4">
          {!!presets.data?.length && <>
            <Select aria-label="Saved presets" className="w-48" value={preset} options={[["", "Saved presets"], ...presets.data.map((p: Json) => [p.id, p.name])]} onValue={(id) => {
              setPreset(id);
              const p = presets.data.find((x: Json) => String(x.id) === id);
              if (p) setParams(clean(p.params));
            }} />
            <Action disabled={!preset} run={async () => { await api.del(`/api/screener/presets/${preset}`); setPreset(""); await refresh("/api/screener/presets"); return "Preset deleted."; }}>Delete preset</Action>
          </>}
          <Input aria-label="Preset name" placeholder="Preset name" className="w-44" value={name} onChange={(e) => setName(e.target.value)} />
          <Action disabled={!name.trim()} run={async () => { await api.post("/api/screener/presets", { name: name.trim(), params: current() }); setName(""); await refresh("/api/screener/presets"); return `Saved “${name}”.`; }}>Save preset</Action>
          <Action disabled={warming} run={async () => { await api.post(`/api/screener/warm?market=${active.market ?? "ALL"}`); setWarming(true); await refresh("/api/screener/warm"); }}>Prepare forecasts</Action>
          {warm.data?.total > 0 && <span className="text-muted-foreground">{warming ? "Preparing" : "Ready"}: {warm.data.done}/{warm.data.total}</span>}
        </div>
      </Section>
      <Section title="Results" description={results.data && `${plural(results.data.count, "match").replace("matchs", "matches")}${results.data.fast ? ", quotes only" : `, ${results.data.horizon_days}-day horizon`}`}>
        {results.isLoading && <p className="text-muted-foreground">Fast mode skips forecasts and loads right away.</p>}
        <Async q={results} rows={10}>{(d) => <DataTable key={query} rows={d.results} empty="No stocks match these filters." columns={d.fast ? FAST : FULL} />}</Async>
      </Section>
    </Page>
  );
}
