import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { LightweightPriceChart } from "@/components/charts/LightweightPriceChart";
import { PriceChart } from "@/components/charts/PriceChart";
import { Action, Async, Change, DataTable, Page, Section, Segmented, Select, Signal, Stats, Toolbar } from "@/components/shared";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { api, qs, queryClient, useApi, type Json, type NiftyEngineOutput } from "@/lib/api";
import { smaValues } from "@/lib/charts/indicators";
import type { Bar } from "@/lib/charts/engine";
import { money, pct, signed } from "@/lib/format";
import { Flows, SectorRotation } from "./Market";

const NONE: Bar[] = [];

function positiveFinite(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) && value > 0 ? value : null;
}

// REST chain receipt time is not exchange observation time.
function chainSpot(chain: Json): number | null {
  return chain.provider === "upstox" && chain.underlying_instrument === "NSE_INDEX|Nifty 50"
    && chain.is_simulated === false ? positiveFinite(chain.current_price) : null;
}

function forecastPoints(reference: unknown, target: unknown): number | null {
  const base = positiveFinite(reference);
  const price = positiveFinite(target);
  return base !== null && price !== null ? price - base : null;
}

export default function Nifty() {
  const [range, setRange] = useState("6M");
  const [type, setType] = useState("candles");
  const [chartEngine, setChartEngine] = useState("classic");
  const [bar, setBar] = useState<Bar | null>(null);
  const quote = useApi("/api/stocks/NIFTY", { every: 10_000 });
  const upstoxStatus = useApi("/api/brokers/upstox/status", { every: 30_000 });
  const upstoxConnected = !upstoxStatus.isError && upstoxStatus.data?.connected === true;
  const [clock, setClock] = useState(Date.now);
  useEffect(() => {
    if (!upstoxConnected) return;
    setClock(Date.now());
    const tick = window.setInterval(() => setClock(Date.now()), 1000);
    return () => window.clearInterval(tick);
  }, [upstoxConnected]);
  const upstoxQuote = useApi(upstoxConnected ? "/api/broker-quote?provider=upstox&symbol=NIFTY" : null, { every: 30_000 });
  const upstoxStream = useApi(upstoxConnected ? "/api/brokers/upstox/stream" : null, { every: 5_000 });
  const enginesQ = useApi("/api/nifty/engines");
  const [historySource, setHistorySource] = useState("market");
  const cacheSelected = upstoxConnected && historySource === "upstox";
  const history = useApi(`/api/stocks/NIFTY/history?range=${range}&format=ohlc&agg=day${cacheSelected ? "&source=upstox" : ""}`);
  const [predData, setPredData] = useState<Json | null>(null);
  const [predLoading, setPredLoading] = useState(false);
  const [predError, setPredError] = useState<string | null>(null);
  const generatePrediction = async () => {
    setPredLoading(true);
    setPredError(null);
    setPredData(null);
    try {
      setPredData(await api.get(upstoxConnected ? "/api/stocks/NIFTY/prediction?source=upstox" : "/api/stocks/NIFTY/prediction"));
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
  const chainDisplayedSpot = chainQ.isError ? null : chainSpot(chain);
  const streamObservation = upstoxStream.data?.observations?.["NSE_INDEX|Nifty 50"];
  const streamAge = (Math.max(clock, upstoxStream.dataUpdatedAt) - Date.parse(streamObservation?.source_ts ?? "")) / 1000;
  const streamPrice = !upstoxStream.isError && upstoxStream.data?.connected === true
    && streamObservation?.instrument === "NSE_INDEX|Nifty 50" && streamObservation?.source === "upstox"
    && streamObservation?.is_simulated === false && streamObservation?.freshness_state === "live"
    && streamAge >= 0 && streamAge <= 15 ? positiveFinite(streamObservation.price) : null;

  const chainRows = useMemo(() => {
    const map = new Map<number, Json>();
    for (const c of chain.calls ?? []) map.set(c.strike, { strike: c.strike, call: c, put: {} });
    for (const p of chain.puts ?? []) map.set(p.strike, { strike: p.strike, call: {}, ...map.get(p.strike), put: p });
    return [...map.values()].sort((a, b) => a.strike - b.strike);
  }, [chain]);
  const expiries: string[] = chain.expiries ?? (chain.expiry ? [chain.expiry] : []);
  const breadth = useApi("/api/market-breadth?market=IN");
  const [backfillFrom, setBackfillFrom] = useState("");
  const [backfillTo, setBackfillTo] = useState("");
  const [backfillInterval, setBackfillInterval] = useState("5minute");
  const [backfillOffset, setBackfillOffset] = useState<number | null>(0);
  const [backfillBusy, setBackfillBusy] = useState(false);
  const [backfillStatus, setBackfillStatus] = useState("");
  const [captureHorizon, setCaptureHorizon] = useState("intraday");
  const [captureInterval, setCaptureInterval] = useState("5minute");
  const [replayDate, setReplayDate] = useState("");
  const [replayStep, setReplayStep] = useState("15");
  const replayQuery = qs({ date: replayDate, step_minutes: replayStep === "15" ? null : replayStep });
  const researchQ = useApi(`/api/nifty/research-ux${replayQuery ? "?" + replayQuery : ""}`);
  const series: Bar[] = history.data?.series ?? NONE;
  const lines = useMemo(() => [{ values: smaValues(series.map((p) => p.close), 50), color: "#388bfd", label: "SMA50" }], [series]);
  return (
    <Page title="NIFTY 50" description="Market history, display-only Upstox option-chain snapshot and experimental forecasts." actions={<>
      <Button asChild variant="outline"><Link to="/stock/NIFTY">Full analysis</Link></Button>
      <Button asChild variant="outline"><Link to="/indices/options?name=NIFTY">Option chain</Link></Button>
    </>}>
      {upstoxConnected && (
        <Section title="Upstox spot (NIFTY 50)" description="Read-only quotes; REST snapshots are not verified live observations. Stream data is separate from the simulated history and option chain." actions={<>
          {!upstoxStream.isError && upstoxStream.data && (upstoxStream.data.running
            ? <Action run={async () => { await api.del("/api/brokers/upstox/stream"); await queryClient.invalidateQueries({ queryKey: ["/api/brokers/upstox/stream"] }); return "Stream stopped."; }}>Stop stream</Action>
            : <Action run={async () => { await api.post("/api/brokers/upstox/stream", { symbols: ["NSE_INDEX|Nifty 50"] }); await queryClient.invalidateQueries({ queryKey: ["/api/brokers/upstox/stream"] }); return "Stream start requested."; }}>Start stream</Action>)}
        </>}>
          <Stats items={[
            ["NIFTY stream observation", money(streamPrice, "INR"), <Badge variant={streamPrice === null ? "warning" : "secondary"}>{streamPrice === null ? "Fresh NIFTY observation unavailable" : "Fresh exchange tick · display only"}</Badge>],
            ["Stream observation time", streamObservation?.source_ts ?? "Unavailable"],
          ]} />
          <Async q={upstoxQuote} rows={2}>{(u) => {
            const valid = u.configured === true && u.provider === "upstox" && u.instrument_key === "NSE_INDEX|Nifty 50";
            return <Stats items={[
              ["REST quote (display only)", money(valid ? positiveFinite(u.price) : null, "INR"), <Badge variant="warning">Exchange freshness unverified</Badge>],
              ["REST quote timestamp", valid ? (u.timestamp ?? "Unavailable") : "Unavailable"],
              ["Change from prior close", valid && typeof u.change_pct === "number" && Number.isFinite(u.change_pct) ? pct(u.change_pct) : "Unavailable"],
              ["Open", money(valid ? positiveFinite(u.ohlc?.open) : null, "INR")],
              ["Day high", money(valid ? positiveFinite(u.ohlc?.high) : null, "INR")],
              ["Day low", money(valid ? positiveFinite(u.ohlc?.low) : null, "INR")],
              ["Close (as reported)", money(valid ? positiveFinite(u.ohlc?.close) : null, "INR")],
            ]} />;
          }}</Async>
        </Section>
      )}
      <Async q={quote} rows={2}>{(d) => (
        <Stats items={[
          ["Last price", money(d.price, "INR"), <Change value={d.change_pct} />], ["Open", money(d.open, "INR")], ["Day high", money(d.high, "INR")], ["Day low", money(d.low, "INR")],
          ["MarketEngine quote source", d.provenance?.source ?? d.data_source ?? "Unavailable", <Badge variant="warning">{(d.provenance?.freshness_state ?? d.freshness_state) === "live" ? "Exchange freshness unverified" : (d.provenance?.freshness_state ?? d.freshness_state ?? "unavailable")}</Badge>],
        ]} />
      )}</Async>
      <Section title="Price" description={cacheSelected ? "Authorized historical Upstox cache · coverage unverified; never live." : "MarketEngine history (may include simulated or approximate bars); not a verified Upstox live-candle feed."} actions={<>
        {upstoxConnected && <Segmented label="Data source" options={[["market", "Offline / MarketEngine"], ["upstox", "Upstox cached"]]} value={historySource} onValue={(value) => { setHistorySource(value); setBar(null); }} />}
        <Segmented label="Renderer" options={[["lightweight", "Pro Chart (preview)"], ["classic", "Classic"]]} value={chartEngine} onValue={setChartEngine} />
        <Segmented label="Range" options={["1D", "1W", "1M", "6M", "1Y", "5Y"]} value={range} onValue={setRange} />
        <Segmented label="Chart type" options={[["candles", "Candles"], ["line", "Line"], ["area", "Area"], ["bar", "Bars"]]} value={type} onValue={setType} />
      </>}>
        <Async q={history} rows={8}>{() => cacheSelected && series.length === 0
          ? <p className="text-sm text-muted-foreground">No eligible cached Upstox bars for this range. No simulated fallback.</p>
          : chartEngine === "lightweight"
          ? <LightweightPriceChart symbol="NIFTY" series={series} type={type} lines={lines} onHover={setBar} />
          : <PriceChart symbol="NIFTY" series={series} type={type} lines={lines} onHover={setBar} />}</Async>
        <Toolbar className="min-h-5 text-muted-foreground tabular-nums">{bar ? `${bar.date}: open ${money(bar.open, "INR")}, high ${money(bar.high, "INR")}, low ${money(bar.low, "INR")}, close ${money(bar.close, "INR")}` : "Point at the chart to read a day's prices."}</Toolbar>
      </Section>
      <Section title="Forecast" description={upstoxConnected ? "Research-only forecast using your authorized Upstox historical cache. Missing inputs abstain; coverage and accuracy are unverified." : "Experimental historical-model forecast; offline inputs may be simulated. Targets and points are fixed to the forecast reference price."} actions={
        <Button onClick={generatePrediction} disabled={predLoading}>{predLoading ? "Generating…" : "Generate"}</Button>
      }>
        {predError && <p className="text-sm text-destructive">{predError}</p>}
        {!predData && !predLoading && !predError && <p className="text-sm text-muted-foreground">Click Generate to run the NIFTY 50 forecast.</p>}
        {predData && <>
          <div className="flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
            <Badge variant="warning">Experimental · Uncalibrated</Badge>
            <span>{predData.source === "upstox" ? "Upstox cache · research only" : "MarketEngine · demo / unverified"}</span>
            <span>Forecast reference: {money(positiveFinite(predData.current_price), "INR")}</span>
            {predData.generated_at && <span>Generated: {predData.generated_at}</span>}
          </div>
          {predData.classification === "NO_SIGNAL" && <p className="text-sm text-muted-foreground">NO_SIGNAL: {predData.reason ?? "Required inputs unavailable."}</p>}
          <DataTable rows={predData.classification === "NO_SIGNAL" ? [] : (predData.predictions ?? [])} rowKey={(r) => r.horizon_days} empty="No forecast available." columns={[
          { head: "Horizon", cell: (r) => `${r.horizon_days}d` }, { head: "Predicted points", cell: (r) => signed(forecastPoints(predData.current_price, r.predicted_price), " pts") }, { head: "Forecast target", cell: (r) => money(positiveFinite(r.predicted_price), "INR") }, { head: "Change", cell: (r) => <Change value={r.change_pct} /> },
          { head: "80% range", cell: (r) => `${money(r.low, "INR")} – ${money(r.high, "INR")}` }, { head: "Signal", cell: (r) => <Signal value={predData.signals?.[String(r.horizon_days)] ?? predData.signal} /> },
          { head: "Past directional accuracy", cell: (r) => predData.research_only ? "Not validated" : pct(predData.backtest?.ensemble_by_horizon?.[r.horizon_days]?.directional_accuracy_pct) },
        ]} />
        </>}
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
        <div className="rounded-lg border p-3 space-y-2">
          <p className="text-sm font-medium">Populate NIFTY private cache</p>
          <p className="text-xs text-muted-foreground">Connect Upstox first. Select prior dates (weekly ranges must run Monday to Sunday). Each click requests a bounded page for NIFTY only; verified constituent membership must be collected separately.</p>
          <div className="flex flex-wrap gap-3 items-end">
            <label className="text-sm">From (IST)
              <input type="date" aria-label="Backfill from date" value={backfillFrom} disabled={backfillBusy}
                onChange={(e) => { setBackfillFrom(e.target.value); setBackfillOffset(0); setBackfillStatus(""); }}
                className="block rounded-md border bg-background px-2 py-1" />
            </label>
            <label className="text-sm">To (IST)
              <input type="date" aria-label="Backfill to date" value={backfillTo} disabled={backfillBusy}
                onChange={(e) => { setBackfillTo(e.target.value); setBackfillOffset(0); setBackfillStatus(""); }}
                className="block rounded-md border bg-background px-2 py-1" />
            </label>
            <label className="text-sm">Cache interval
              <select aria-label="Backfill interval" value={backfillInterval} disabled={backfillBusy}
                onChange={(e) => { setBackfillInterval(e.target.value); setBackfillOffset(0); setBackfillStatus(""); }}
                className="block rounded-md border bg-background px-2 py-1">
                <option value="5minute">5 minutes</option>
                <option value="15minute">15 minutes</option>
                <option value="day">Daily</option>
                <option value="week">Weekly</option>
              </select>
            </label>
            <Button variant="outline" disabled={!upstoxConnected || !backfillFrom || !backfillTo || backfillFrom > backfillTo || backfillOffset === null || backfillBusy}
              onClick={async () => {
                setBackfillBusy(true);
                setBackfillStatus("");
                try {
                  const result = await api.post("/api/brokers/upstox/candles/backfill", {
                    instrument_keys: ["NSE_INDEX|Nifty 50"], interval: backfillInterval,
                    from: backfillFrom, to: backfillTo, offset: backfillOffset,
                  });
                  const next = result.next_offset;
                  if (next !== null && (typeof next !== "number" || !Number.isInteger(next) || backfillOffset === null || next <= backfillOffset)) {
                    setBackfillStatus("Unexpected backfill response. No automatic retry; check provider status.");
                    return;
                  }
                  setBackfillOffset(next);
                  setBackfillStatus(next === null ? "Requested pages finished; actual coverage remains unverified." : "Page finished. Continue with the next page when ready.");
                } catch {
                  setBackfillStatus("Backfill stopped. Check credentials, provider limits or conflicts before retrying; no automatic retry.");
                } finally {
                  setBackfillBusy(false);
                }
              }}>{backfillBusy ? "Requesting…" : backfillOffset === null ? "Pages finished" : backfillOffset > 0 ? "Continue backfill" : "Backfill NIFTY"}</Button>
          </div>
          {backfillStatus && <p role="status" className="text-xs text-muted-foreground">{backfillStatus}</p>}
        </div>
        <div className="rounded-lg border p-3 space-y-2">
          <p className="text-sm font-medium">Collect current research features</p>
          <p className="text-xs text-muted-foreground">Save the currently available private Upstox cache at the server's current time. This captures cache-based technical and available derivative features only, not a complete verified feature bundle. It does not fetch candles, generate forecasts, or count toward live validation.</p>
          <div className="flex flex-wrap gap-3 items-end">
            <label className="text-sm">Capture horizon
              <select aria-label="Capture horizon" value={captureHorizon} onChange={(e) => setCaptureHorizon(e.target.value)}
                className="block rounded-md border bg-background px-2 py-1">
                <option value="intraday">Intraday</option>
                <option value="1d">1 day</option>
                <option value="5d">5 days</option>
                <option value="20d">20 days</option>
              </select>
            </label>
            {captureHorizon === "intraday" && <label className="text-sm">Capture interval
              <select aria-label="Capture interval" value={captureInterval} onChange={(e) => setCaptureInterval(e.target.value)}
                className="block rounded-md border bg-background px-2 py-1">
                <option value="5minute">5 minutes</option>
                <option value="15minute">15 minutes</option>
              </select>
            </label>}
            <Action run={async () => {
              const result = await api.post("/api/nifty/research-capture", {
                horizon: captureHorizon, interval: captureHorizon === "intraday" ? captureInterval : "day",
                expiry: chain.expiry ?? "NONE",
              });
              return `Research snapshot: ${result.available} available, ${result.missing} missing. Not evaluation evidence.`;
            }}>Capture now</Action>
          </div>
        </div>
        <div className="flex flex-wrap gap-3 items-end">
          <label className="text-sm">Replay session (IST)
            <input type="date" aria-label="Replay session date" value={replayDate}
              onChange={(e) => setReplayDate(e.target.value)}
              className="block rounded-md border bg-background px-2 py-1" />
          </label>
          <label className="text-sm">Replay interval
            <select aria-label="Replay interval" value={replayStep}
              onChange={(e) => setReplayStep(e.target.value)}
              className="block rounded-md border bg-background px-2 py-1">
              <option value="5">5 minutes</option>
              <option value="15">15 minutes</option>
            </select>
          </label>
          <Button variant="outline" onClick={() => setReplayDate("")}>Today (IST)</Button>
        </div>
        <Async q={researchQ} rows={2}>{(d) => (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs text-muted-foreground">
            <div className="rounded-lg border p-3 space-y-1">
              <div className="flex items-center justify-between">
                <span className="font-medium text-foreground">Explanation ({d.explanation?.classification ?? "NO_SIGNAL"})</span>
                <Badge variant="secondary">{d.explanation?.regime ?? "UNCLEAR"}</Badge>
              </div>
              <p>Uncertainty: {d.explanation?.uncertainty_reason ?? "NO_DATA_UNAVAILABLE"} · Version: {d.version}</p>
              <p>Invalidation: {d.explanation?.invalidation_rule ?? "—"}</p>
            </div>
            <div className="rounded-lg border p-3 space-y-1">
              <div className="flex items-center justify-between">
                <span className="font-medium text-foreground">Replay &amp; Champion-Challenger</span>
                <Badge variant="warning">{d.champion_challenger?.status ?? "BLOCKED"}</Badge>
              </div>
              <p>{d.replay?.label ?? "Historical Replay (Research Only)"}: {d.replay?.status ?? "unavailable"}</p>
              <p>Session: {d.replay?.session_date ?? "—"} · {d.replay?.step_minutes ?? 15} minute origins</p>
              <p>Not live or evaluation evidence. Missing verified features and options require abstention.</p>
              {Array.isArray(d.replay?.steps) && d.replay.steps.length > 0 ? (
                <div className="max-h-64 overflow-auto">
                  <DataTable rows={d.replay.steps as Json[]} rowKey={(r) => r.origin_ts} columns={[
                    { head: "Origin (IST)", cell: (r) => String(r.origin_ts).slice(11, 16) },
                    { head: "Result", cell: (r) => r.classification },
                    { head: "Bars", cell: (r) => r.known_bar_count },
                    { head: "Reason", cell: (r) => r.reason ?? "—" },
                  ]} />
                </div>
              ) : <p>No eligible cached steps for this session.</p>}
              <p>Matched origins: {d.champion_challenger?.matched_origins ?? 0} · Baseline delta: {d.champion_challenger?.baseline_delta_pts ?? "—"}</p>
            </div>
          </div>
        )}</Async>
      </Section>
      <Section title="NIFTY 50 Option Chain (Upstox)" actions={<>
        {expiries.length > 0 && <Select aria-label="Expiry" className="w-36" options={expiries} value={chain.expiry} onValue={setExpiry} />}
        <Action run={async () => { queryClient.setQueryData([chainUrl], await api.post(chainUrl.replace("/chain?", "/chain/refresh?"))); return "Chain refreshed."; }}>Refresh chain</Action>
      </>}>
        <Async q={chainQ} rows={6}>{() => <>
          {chainQ.isError && <p className="text-sm text-destructive">Chain refresh failed; the displayed response may be outdated.</p>}
          <Stats items={[
            ["Upstox option-chain snapshot", money(chainDisplayedSpot, "INR"), <Badge variant="warning">Display only</Badge>],
            ["Response received (not exchange time)", typeof chain.fetched_at === "string" ? chain.fetched_at : "—"],
          ]} />
          <p className="text-sm text-muted-foreground">Exchange timestamp unavailable; freshness is unverified. Refresh manually. This snapshot is not used for chart candles or forecast targets.</p>
          <DataTable rows={chainRows} rowKey={(r) => r.strike} empty="Connect Upstox in Settings to load NIFTY option chain." columns={[
          { head: "Call OI", cell: (r) => r.call?.open_interest ?? "—" }, { head: "Call LTP", cell: (r) => r.call?.last_price ?? "—" },
          { head: "Strike", cell: (r) => r.strike },
          { head: "Put LTP", cell: (r) => r.put?.last_price ?? "—" }, { head: "Put OI", cell: (r) => r.put?.open_interest ?? "—" },
        ]} /></>}</Async>
      </Section>
      <Section title="India market breadth">
        <Async q={breadth} rows={2}>{(d) => <Stats items={[["Above 50-day average", pct(d.pct_above_sma50)], ["Above 200-day average", pct(d.pct_above_sma200)], ["Advancing today", pct(d.pct_advancers_today)], ["Average RSI(14)", d.avg_rsi_14]]} />}</Async>
      </Section>
      <Flows />
      <SectorRotation market="IN" />
    </Page>
  );
}
