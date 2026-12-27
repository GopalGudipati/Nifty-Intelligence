import { useParams } from "react-router-dom";
import { Action, ApiForm, Async, Change, NumField, num, Page, Section, SelectField, Stats, TextField } from "@/components/shared";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { api, refresh, useApi, type Json } from "@/lib/api";
import { money, signed } from "@/lib/format";
import { alertBody, alertMessage, CONDITIONS } from "../Alerts";
import { BacktestTab } from "./BacktestTab";
import { ChartPanel } from "./ChartPanel";
import { ForecastTab } from "./ForecastTab";
import { FundamentalsTab } from "./FundamentalsTab";
import { NewsTab } from "./NewsTab";
import { OptionsTab } from "./OptionsTab";

function BrokerQuote({ symbol, currency }: { symbol: string; currency: string }) {
  const { data: d } = useApi(`/api/broker-quote?symbol=${encodeURIComponent(symbol)}`);
  if (d?.configured && d.price != null) return <span className="text-muted-foreground">Your broker ({d.provider}): {money(d.price, currency)}{d.timestamp && ` at ${d.timestamp}`}</span>;
  return d?.error ? <span className="text-muted-foreground">Broker quote unavailable: {d.error}</span> : null;
}

function Trade({ symbol, quote }: { symbol: string; quote: Json }) {
  return (
    <div className="grid gap-5 lg:grid-cols-2">
      <Section title="Add to portfolio">
        <ApiForm submit="Add holding" className="lg:grid-cols-2" onSubmit={async (v) => { await api.post("/api/portfolio", { symbol, qty: num(v.qty), buy_price: num(v.buy_price) ?? null }); await refresh("/api/portfolio"); return `Added ${v.qty} ${symbol} to your portfolio.`; }}>
          <NumField label="Quantity" name="qty" min={0} defaultValue={1} required /><NumField label="Buy price (optional)" name="buy_price" min={0} placeholder={String(quote.price)} />
        </ApiForm>
      </Section>
      <Section title="Price alert">
        <ApiForm submit="Create alert" className="lg:grid-cols-2" onSubmit={async (v) => { const a = await api.post("/api/alerts", alertBody({ ...v, symbol })); await refresh("/api/alerts"); return alertMessage(a); }}>
          <SelectField label="Condition" name="condition" options={CONDITIONS} /><NumField label="Target price" name="target_price" min={0} /><NumField label="Trailing %" name="trailing_pct" min={0} max={90} placeholder="Trailing only" /><TextField label="Note" name="note" maxLength={200} />
        </ApiForm>
      </Section>
    </div>
  );
}

export default function Stock() {
  const symbol = useParams().symbol!.toUpperCase();
  const q = useApi(`/api/stocks/${encodeURIComponent(symbol)}`, { every: 5000 });
  const prediction = useApi(`/api/stocks/${encodeURIComponent(symbol)}/prediction?refresh=1`);
  if (!q.data) return <Page title={symbol}><Async q={q} rows={8}>{() => null}</Async></Page>;
  const d = q.data, p = d.provenance ?? {}, currency = d.currency;
  const age = p.age_seconds == null ? "" : p.age_seconds < 3600 ? "" : `, ${Math.round(p.age_seconds / 3600)}h old`;
  return (
    <Page key={symbol} title={symbol} description={`${d.name} · ${d.sector}`} actions={
      <Action run={async () => { await (d.watched ? api.del(`/api/watchlist/${encodeURIComponent(symbol)}`) : api.post("/api/watchlist", { symbol })); await refresh(`/api/stocks`, "/api/watchlist"); }}>{d.watched ? "Remove from watchlist" : "Add to watchlist"}</Action>
    }>
      <div className="flex flex-wrap items-baseline gap-x-4 gap-y-1">
        <span className="text-3xl font-semibold tabular-nums">{money(d.price, currency)}</span>
        <Change value={d.change}>{signed(d.change)} ({signed(d.change_pct, "%")}) today</Change>
        <BrokerQuote symbol={symbol} currency={currency} />
      </div>
      {p.freshness_state && p.freshness_state !== "live" && <Alert variant="warning">Prices are {p.freshness_state}{age} (source: {p.source ?? d.data_source ?? "unknown"}).</Alert>}
      <ChartPanel symbol={symbol} quote={d} prediction={prediction.data} />
      <Stats items={[["Open", money(d.open, currency)], ["Previous close", money(d.prev_close, currency)], ["Day high", money(d.high, currency)], ["Day low", money(d.low, currency)], ["Volume", d.volume?.toLocaleString()], ["Updated", new Date(d.updated_at).toLocaleTimeString(), <Badge variant="outline">{p.source ?? d.data_source}</Badge>]]} />
      <Tabs defaultValue="forecast">
        <TabsList>{[["forecast", "Forecast"], ["fundamentals", "Fundamentals"], ["options", "Options"], ["backtest", "Backtest"], ["news", "News and peers"], ["trade", "Buy and alerts"]].map(([v, l]) => <TabsTrigger key={v} value={v}>{l}</TabsTrigger>)}</TabsList>
        <TabsContent value="forecast"><ForecastTab symbol={symbol} q={prediction} /></TabsContent>
        <TabsContent value="fundamentals"><FundamentalsTab symbol={symbol} currency={currency} /></TabsContent>
        <TabsContent value="options"><OptionsTab symbol={symbol} currency={currency} earningsIn={prediction.data?.earnings?.days_to} /></TabsContent>
        <TabsContent value="backtest"><BacktestTab symbol={symbol} /></TabsContent>
        <TabsContent value="news"><NewsTab symbol={symbol} /></TabsContent>
        <TabsContent value="trade"><Trade symbol={symbol} quote={d} /></TabsContent>
      </Tabs>
    </Page>
  );
}
