import { useState } from "react";
import { Action, ApiForm, Async, DataTable, DownloadLink, MarketSelect, Muted, Page, Section, Select, Stats, Sym, SymbolField, type Column } from "@/components/shared";
import { Badge } from "@/components/ui/badge";
import { Canvas } from "@/components/shared/canvas";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { api, qs, refresh, useApi, type Json, type NiftyEnginesResponse } from "@/lib/api";
import { drawCalChart } from "@/lib/charts/panels";
import { country, pct } from "@/lib/format";

const entries = (obj: Json, key = "key"): Json[] => Object.entries<Json>(obj ?? {}).map(([k, v]) => ({ [key]: k, ...v }));
const horizon: Column = { head: "Horizon", cell: (r) => `${r.key}d` };
const byKey = (r: Json) => r.key;

const ModelTable = ({ models }: { models: Json }) => (
  <DataTable rows={entries(models)} rowKey={byKey} empty="No data yet." columns={[
    { head: "Model", cell: (m) => m.key }, ...["1", "7", "30", "90"].map((h): Column => ({ head: `${h}d direction`, cell: (m) => pct(m.by_horizon[h]?.directional_accuracy_pct) })),
    { head: "Overall direction", cell: (m) => pct(m.overall.directional_accuracy_pct) }, { head: "Overall error", cell: (m) => pct(m.overall.mape_pct) },
  ]} />
);

function Models({ market }: { market: string }) {
  const [symbol, setSymbol] = useState("");
  const all = useApi(`/api/model-accuracy?market=${market}`);
  const one = useApi(symbol ? `/api/stocks/${encodeURIComponent(symbol)}/model-accuracy` : null);
  return <>
    <Section title="Per-model accuracy" actions={<DownloadLink href="/api/reports/model-accuracy.csv">Download CSV</DownloadLink>}><Async q={all} rows={6}>{(d) => <ModelTable models={d.models} />}</Async></Section>
    <Section title="One symbol">
      <ApiForm submit="Show models" className="sm:grid-cols-[12rem] lg:grid-cols-[12rem]" onSubmit={async (v) => setSymbol(v.symbol.trim().toUpperCase())}><SymbolField /></ApiForm>
      {symbol && <Async q={one}>{(d) => <><Muted>{symbol}, tested from {d.origins_per_symbol} past dates.</Muted><ModelTable models={d.models} /></>}</Async>}
    </Section>
  </>;
}

function Intervals({ market }: { market: string }) {
  const cal = useApi(`/api/interval-calibration?market=${market}`);
  const cov = useApi(`/api/earnings-coverage?market=${market}`);
  const react = useApi(`/api/earnings-reactions?market=${market}`);
  return <>
    <Section title="Interval calibration" description="How often the real price landed inside the predicted range. The target is 80%.">
      <Async q={cal}>{(d) => <>
        <Canvas label="Interval coverage by horizon" height={220} deps={[d]} draw={(c) => drawCalChart(c, d.by_horizon)} />
        <DataTable rows={entries(d.by_horizon)} rowKey={byKey} columns={[horizon, { head: "Tests", cell: (r) => r.n }, { head: "Coverage", cell: (r) => pct(r.coverage_pct) }]} />
        <Muted>{entries(d.by_confidence).map((r) => `${r.key} confidence: ${pct(r.coverage_pct)} (${r.n} tests)`).join(" · ")}</Muted>
      </>}</Async>
    </Section>
    <Section title="Around earnings" description="Coverage when an earnings date falls inside the forecast, before and after widening the range.">
      <Async q={cov}>{(d) => <>
        <DataTable rows={entries(d.by_horizon)} rowKey={byKey} columns={[horizon, { head: "Tests", cell: (r) => r.n }, { head: "Original range", cell: (r) => pct(r.coverage_raw_pct) }, { head: "Widened range", cell: (r) => pct(r.coverage_widened_pct) }]} />
        <Muted>{entries(d.by_surprise_bucket).map((r) => `${r.key} surprise: ${pct(r.coverage_widened_pct)} (${r.n})`).join(" · ")}</Muted>
      </>}</Async>
      <Async q={react} rows={1} quiet>{(d) => <Muted>{d.overall?.n ? `Earnings-day moves (${d.overall.n}): average ${d.overall.avg_abs_reaction_pct}%, median ${d.overall.median_abs_reaction_pct}%. Average 5-day drift after: ${d.avg_5d_drift_pct}%.` : "No earnings reactions recorded yet."}</Muted>}</Async>
    </Section>
  </>;
}

function Relative({ market }: { market: string }) {
  const acc = useApi(`/api/relative-accuracy?market=${market}`);
  const buckets = useApi(`/api/relative-buckets?market=${market}`);
  return <>
    <Section title="Against sector peers" description="Whether stocks beat or missed their peers as predicted."><Async q={acc}>{(d) => <DataTable rows={entries(d.by_horizon)} rowKey={byKey} columns={[horizon, { head: "Tests", cell: (r) => r.matured }, { head: "Direction correct", cell: (r) => pct(r.directional_accuracy_pct) }, { head: "Average error (points)", cell: (r) => r.mae_pp ?? "—" }]} />}</Async></Section>
    <Section title="By predicted outcome"><Async q={buckets}>{(d) => <DataTable rows={entries(d.buckets)} rowKey={byKey} columns={[{ head: "Prediction", cell: (r) => r.key }, { head: "Scored", cell: (r) => r.n }, { head: "Actual vs peers", cell: (r) => pct(r.avg_actual_relative_pct) }, { head: "Correct", cell: (r) => pct(r.hit_pct) }]} />}</Async></Section>
  </>;
}

function NiftyEnginesLedger() {
  const [horizonFilter, setHorizonFilter] = useState("all");
  const [regimeFilter, setRegimeFilter] = useState("all");
  const q = useApi(`/api/nifty/engines?${qs({ horizon: horizonFilter, regime: regimeFilter })}`);
  return (
    <Section title="NIFTY Engines & Calibration Ledger" description="Separates real, simulated, and research-only records. Experimental engines remain uncalibrated until Phase 5 SHIP." actions={<>
      <Select aria-label="Horizon" className="w-32" options={[["all", "All horizons"], ["open", "Pre-market"], ["30m", "30m"], ["next_close", "Next close"]]} value={horizonFilter} onValue={setHorizonFilter} />
      <Select aria-label="Regime" className="w-36" options={[["all", "All regimes"], ["TRENDING_UP", "Trending Up"], ["SIDEWAYS", "Sideways"], ["HIGH_VOLATILITY", "High Vol"]]} value={regimeFilter} onValue={setRegimeFilter} />
    </>}>
      <Async q={q} rows={4}>{(raw) => { const d = raw as NiftyEnginesResponse; return <>
        <div className="flex flex-wrap items-center gap-2 mb-3 text-sm">
          <Badge variant={d.ledger.decision === "SHIP" ? "default" : "warning"}>Gate: {d.ledger.decision}</Badge>
          <span className="text-muted-foreground">Real: {d.source_counts.real} · Simulated: {d.source_counts.simulated} · Research-only: {d.source_counts.research_only}</span>
          {d.ledger.reason && <span className="text-muted-foreground">({d.ledger.reason})</span>}
        </div>
        <Stats items={[
          ["Samples", d.ledger.candidate.total ?? 0],
          ["Abstained", d.ledger.candidate.abstained ?? 0],
          ["Brier score", d.ledger.candidate.brier_score ?? "—"],
          ["Log loss", d.ledger.candidate.log_loss ?? "—"],
          ["Interval coverage", d.ledger.candidate.range_coverage ?? "—"],
        ]} />
      </>; }}</Async>
    </Section>
  );
}

export default function Accuracy() {
  const [market, setMarket] = useState("US"); // all markets takes many minutes on a cold server
  const [source, setSource] = useState("any");
  const q = useApi(`/api/prediction-accuracy?market=${market}&source=${source}`);
  const maturing = useApi("/api/prediction-accuracy/maturing?days=30");
  return (
    <Page title="Forecast accuracy" description="Every forecast is logged, then scored against the real price once its horizon has passed." actions={<>
      <MarketSelect value={market} onValue={setMarket} />
      <Select aria-label="Source" className="w-40" options={[["any", "Live and history"], ["backfill", "History only"], ["live", "Live only"]]} value={source} onValue={setSource} />
      <Action run={async () => { const d = await api.post("/api/prediction-accuracy/backfill"); await refresh("/api/prediction-accuracy"); return `${d.inserted} new forecasts added, ${d.total} in total.`; }}>Score past data</Action>
      <DownloadLink href={`/api/reports/accuracy.csv?market=${market}&source=${source}`}>Download CSV</DownloadLink>
    </>}>
      <Tabs defaultValue="overview">
        <TabsList>{[["overview", "Overview"], ["models", "Models"], ["intervals", "Ranges"], ["relative", "Vs sector"], ["nifty", "NIFTY Engines"]].map(([v, l]) => <TabsTrigger key={v} value={v}>{l}</TabsTrigger>)}</TabsList>
        <TabsContent value="overview">
          <Async q={q} rows={6}>{(d) => <>
            <Stats items={[["Logged", d.total], ["Scored", d.matured], ["Waiting", d.pending], ["Direction correct", pct(d.directional_accuracy_pct)], ["Average error (MAPE)", pct(d.mape_pct)]]} />
            <Section title="By horizon"><DataTable rows={entries(d.by_horizon)} rowKey={byKey} empty="No forecasts have reached their horizon yet." columns={[horizon, { head: "Scored", cell: (r) => r.matured }, { head: "Direction correct", cell: (r) => pct(r.directional_accuracy_pct) }, { head: "MAPE", cell: (r) => pct(r.mape_pct) }, { head: "RMSE", cell: (r) => r.rmse_pct ?? "—" }]} /></Section>
            {entries(d.by_market).length > 0 && <Section title="By market"><Stats items={entries(d.by_market).map((r) => [country(r.key), pct(r.directional_accuracy_pct), `${r.matured} scored`])} /></Section>}
            <Section title="By symbol"><DataTable rows={d.by_symbol ?? []} empty="No forecasts have reached their horizon yet." columns={[{ head: "Symbol", cell: (r) => <Sym s={r.symbol} /> }, { head: "Company", cell: (r) => r.name }, { head: "Market", cell: (r) => country(r.country) }, { head: "Scored", cell: (r) => r.matured }, { head: "Direction correct", cell: (r) => pct(r.directional_accuracy_pct) }, { head: "MAPE", cell: (r) => pct(r.mape_pct) }, { head: "RMSE", cell: (r) => r.rmse_pct ?? "—" }]} /></Section>
          </>}</Async>
          <Section title="Live forecasts due in 30 days"><Async q={maturing}>{(d) => <DataTable rows={(d.by_date ?? []).slice(0, 5)} rowKey={(r) => r.date} empty="None due." columns={[{ head: "Date", cell: (r) => r.date }, { head: "Forecasts", cell: (r) => r.count }, { head: "Symbols", cell: (r) => r.symbols.slice(0, 5).join(", ") }]} />}</Async></Section>
        </TabsContent>
        <TabsContent value="models"><Models market={market} /></TabsContent>
        <TabsContent value="intervals"><Intervals market={market} /></TabsContent>
        <TabsContent value="relative"><Relative market={market} /></TabsContent>
        <TabsContent value="nifty"><NiftyEnginesLedger /></TabsContent>
      </Tabs>
    </Page>
  );
}
