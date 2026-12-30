import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { PriceChart } from "@/components/charts/PriceChart";
import { Action, Async, Change, DataTable, Page, Section, Segmented, Select, Signal, Stats, Toolbar } from "@/components/shared";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { api, qs, queryClient, useApi, type Json, type NiftyEngineOutput } from "@/lib/api";
import { smaValues } from "@/lib/charts/indicators";
import type { Bar } from "@/lib/charts/engine";
import { money, pct } from "@/lib/format";
import { Flows, SectorRotation } from "./Market";

const NONE: Bar[] = [];

export default function Nifty() {
  const [range, setRange] = useState("6M");
  const [type, setType] = useState("candles");
  const [bar, setBar] = useState<Bar | null>(null);
  const quote = useApi("/api/stocks/NIFTY", { every: 10_000 });
  const enginesQ = useApi("/api/nifty/engines");
  const history = useApi(`/api/stocks/NIFTY/history?range=${range}&format=ohlc&agg=${range === "1D" ? "intraday" : "day"}`, { keep: true });
  const [predData, setPredData] = useState<Json | null>(null);
  const [predLoading, setPredLoading] = useState(false);
  const [predError, setPredError] = useState<string | null>(null);
  const generatePrediction = async () => {
    setPredLoading(true);
    setPredError(null);
    try {
      setPredData(await api.get("/api/stocks/NIFTY/prediction"));
    } catch (e) {
      setPredError(e instanceof Error ? e.message : "Failed to generate prediction");
    } finally {
      setPredLoading(false);
    }
  };
  const [expiry, setExpiry] = useState("");
  const chainUrl = `/api/indices/NIFTY/options/chain?${qs({ provider: "upstox", expiry })}`;
  const chainQ = useApi(chainUrl);
  const chain = chainQ.data?.chain ?? {};
  const chainRows = useMemo(() => {
    const map = new Map<number, Json>();
    for (const c of chain.calls ?? []) map.set(c.strike, { strike: c.strike, call: c, put: {} });
    for (const p of chain.puts ?? []) map.set(p.strike, { strike: p.strike, call: {}, ...map.get(p.strike), put: p });
    return [...map.values()].sort((a, b) => a.strike - b.strike);
  }, [chain]);
  const expiries: string[] = chain.expiries ?? (chain.expiry ? [chain.expiry] : []);
  const breadth = useApi("/api/market-breadth?market=IN");
  const series: Bar[] = history.data?.series ?? NONE;
  const lines = useMemo(() => [{ values: smaValues(series.map((p) => p.close), 50), color: "#388bfd", label: "SMA50" }], [series]);
  return (
    <Page title="NIFTY 50" description="India market index: price, forecast and market context." actions={<>
      <Button asChild variant="outline"><Link to="/stock/NIFTY">Full analysis</Link></Button>
      <Button asChild variant="outline"><Link to="/indices/options?name=NIFTY">Option chain</Link></Button>
    </>}>
      <Async q={quote} rows={2}>{(d) => (
        <Stats items={[
          ["Last price", money(d.price, "INR"), <Change value={d.change_pct} />], ["Open", money(d.open, "INR")], ["Day high", money(d.high, "INR")], ["Day low", money(d.low, "INR")],
          ["Data source", d.provenance?.source ?? d.data_source, <Badge variant={d.freshness_state === "live" ? "up" : "warning"}>{d.freshness_state}</Badge>],
        ]} />
      )}</Async>
      <Section title="Price" actions={<>
        <Segmented label="Range" options={["1D", "1W", "1M", "6M", "1Y", "5Y"]} value={range} onValue={setRange} />
        <Segmented label="Chart type" options={[["candles", "Candles"], ["line", "Line"]]} value={type} onValue={setType} />
      </>}>
        <Async q={history} rows={8}>{() => <PriceChart symbol="NIFTY" series={series} type={type} lines={lines} onHover={setBar} />}</Async>
        <Toolbar className="min-h-5 text-muted-foreground tabular-nums">{bar ? `${bar.date}: open ${money(bar.open, "INR")}, high ${money(bar.high, "INR")}, low ${money(bar.low, "INR")}, close ${money(bar.close, "INR")}` : "Point at the chart to read a day's prices."}</Toolbar>
      </Section>
      <Section title="Forecast" description="Click Generate to compute NIFTY 50 predictions on demand. Not financial advice." actions={
        <Button onClick={generatePrediction} disabled={predLoading}>{predLoading ? "Generating…" : "Generate"}</Button>
      }>
        {predError && <p className="text-sm text-destructive">{predError}</p>}
        {!predData && !predLoading && !predError && <p className="text-sm text-muted-foreground">Click Generate to run the NIFTY 50 forecast.</p>}
        {predData && <DataTable rows={predData.predictions} rowKey={(r) => r.horizon_days} columns={[
          { head: "Horizon", cell: (r) => `${r.horizon_days}d` }, { head: "Predicted", cell: (r) => money(r.predicted_price, "INR") }, { head: "Change", cell: (r) => <Change value={r.change_pct} /> },
          { head: "80% range", cell: (r) => `${money(r.low, "INR")} – ${money(r.high, "INR")}` }, { head: "Signal", cell: (r) => <Signal value={predData.signals?.[String(r.horizon_days)] ?? predData.signal} /> },
          { head: "Past directional accuracy", cell: (r) => pct(predData.backtest?.ensemble_by_horizon?.[r.horizon_days]?.directional_accuracy_pct) },
        ]} />}
      </Section>
      <Section title="Intraday & Pre-Market Engines" description="Experimental engines (Pre-market gap, 15m/30m/60m intraday, Next-session close). Read-only paper mode." actions={
        <Button asChild variant="outline"><Link to="/accuracy">Accuracy ledger</Link></Button>
      }>
        <div className="flex flex-wrap items-center gap-2 text-sm text-muted-foreground mb-3">
          <Badge variant="warning">Experimental · Uncalibrated</Badge>
          <span>Engine A (Pre-market 8:45–9:15) · Engine B (15m / 30m / 60m) · Engine C (Next close)</span>
        </div>
        <Async q={enginesQ} rows={3}>{(d) => (
          <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
            {(d.engines as NiftyEngineOutput[]).map((e: NiftyEngineOutput) => (
              <div key={`${e.engine}-${e.horizon}`} className="rounded-lg border p-3 text-sm space-y-1.5">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-medium">{e.engine}</span>
                  <Badge variant={e.classification === "NO_SIGNAL" ? "secondary" : "outline"}>{e.classification}</Badge>
                </div>
                <p className="text-xs text-muted-foreground">
                  Horizon: {e.horizon} · Freshness: {e.freshness} · {e.calibrated ? "Calibrated" : "Uncalibrated"} · {e.version}
                </p>
                <p className="text-xs text-muted-foreground">
                  Origin: {e.origin_ts} → Target: {e.target_ts}
                </p>
                {e.probabilities && (
                  <p className="text-xs tabular-nums">
                    Probabilities: B {(e.probabilities.BULLISH * 100).toFixed(0)}% / S {(e.probabilities.SIDEWAYS * 100).toFixed(0)}% / R {(e.probabilities.BEARISH * 100).toFixed(0)}%
                  </p>
                )}
                {e.range.low != null && e.range.high != null && (
                  <p className="text-xs tabular-nums">Interval: {money(e.range.low, "INR")} – {money(e.range.high, "INR")}</p>
                )}
                <p className="text-xs text-muted-foreground">Invalidation: {e.invalidation_rule}</p>
                {e.supporting_evidence.length > 0 && <p className="text-xs text-muted-foreground">Supporting: {e.supporting_evidence.join("; ")}</p>}
                {e.contradictory_evidence.length > 0 && <p className="text-xs text-muted-foreground">Opposing: {e.contradictory_evidence.join("; ")}</p>}
              </div>
            ))}
          </div>
        )}</Async>
      </Section>
      <Section title="NIFTY 50 Option Chain (Upstox)" actions={<>
        {expiries.length > 0 && <Select aria-label="Expiry" className="w-36" options={expiries} value={chain.expiry} onValue={setExpiry} />}
        <Action run={async () => { queryClient.setQueryData([chainUrl], await api.post(chainUrl.replace("/chain?", "/chain/refresh?"))); return "Chain refreshed."; }}>Refresh chain</Action>
      </>}>
        <Async q={chainQ} rows={6}>{() => <DataTable rows={chainRows} rowKey={(r) => r.strike} empty="Connect Upstox in Settings to load NIFTY option chain." columns={[
          { head: "Call OI", cell: (r) => r.call?.open_interest ?? "—" }, { head: "Call LTP", cell: (r) => r.call?.last_price ?? "—" },
          { head: "Strike", cell: (r) => r.strike },
          { head: "Put LTP", cell: (r) => r.put?.last_price ?? "—" }, { head: "Put OI", cell: (r) => r.put?.open_interest ?? "—" },
        ]} />}</Async>
      </Section>
      <Section title="India market breadth">
        <Async q={breadth} rows={2}>{(d) => <Stats items={[["Above 50-day average", pct(d.pct_above_sma50)], ["Above 200-day average", pct(d.pct_above_sma200)], ["Advancing today", pct(d.pct_advancers_today)], ["Average RSI(14)", d.avg_rsi_14]]} />}</Async>
      </Section>
      <Flows />
      <SectorRotation market="IN" />
    </Page>
  );
}
