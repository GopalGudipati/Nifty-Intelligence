import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { PriceChart } from "@/components/charts/PriceChart";
import { Async, Change, DataTable, Page, Section, Segmented, Signal, Stats, Toolbar } from "@/components/shared";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { useApi } from "@/lib/api";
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
  const history = useApi(`/api/stocks/NIFTY/history?range=${range}&format=ohlc&agg=day`, { keep: true });
  const prediction = useApi("/api/stocks/NIFTY/prediction");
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
        <Segmented label="Range" options={["1M", "6M", "1Y", "5Y"]} value={range} onValue={setRange} />
        <Segmented label="Chart type" options={[["candles", "Candles"], ["line", "Line"]]} value={type} onValue={setType} />
      </>}>
        <Async q={history} rows={8}>{() => <PriceChart symbol="NIFTY" series={series} type={type} lines={lines} onHover={setBar} />}</Async>
        <Toolbar className="min-h-5 text-muted-foreground tabular-nums">{bar ? `${bar.date}: open ${money(bar.open, "INR")}, high ${money(bar.high, "INR")}, low ${money(bar.low, "INR")}, close ${money(bar.close, "INR")}` : "Point at the chart to read a day's prices."}</Toolbar>
      </Section>
      <Section title="Forecast" description="Statistical estimate from past prices, with an 80% range. Not financial advice.">
        <Async q={prediction}>{(p) => <DataTable rows={p.predictions} rowKey={(r) => r.horizon_days} columns={[
          { head: "Horizon", cell: (r) => `${r.horizon_days}d` }, { head: "Predicted", cell: (r) => money(r.predicted_price, "INR") }, { head: "Change", cell: (r) => <Change value={r.change_pct} /> },
          { head: "80% range", cell: (r) => `${money(r.low, "INR")} – ${money(r.high, "INR")}` }, { head: "Signal", cell: (r) => <Signal value={p.signals[String(r.horizon_days)]} /> },
          { head: "Past directional accuracy", cell: (r) => pct(p.backtest.ensemble_by_horizon?.[r.horizon_days]?.directional_accuracy_pct) },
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
