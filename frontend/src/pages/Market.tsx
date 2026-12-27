import { Star } from "lucide-react";
import { useDeferredValue, useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { toast } from "sonner";
import { Action, Async, Change, Check, DataTable, Field, MarketSelect, Muted, Page, Section, Select, SelectField, Signal, Stats, Sym, SymbolField, ApiForm, TextField, Toolbar, type Option, type StatItem } from "@/components/shared";
import { Canvas } from "@/components/shared/canvas";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api, refresh, useApi, type Json } from "@/lib/api";
import { drawRRG, drawSparkline } from "@/lib/charts/panels";
import { country, money, pct, plural, signed } from "@/lib/format";

const SORTS: Option[] = [["change_pct", "Sort: % change"], ["price", "Sort: price"], ["name", "Sort: name"], ["volume", "Sort: volume"]];
const DAY = 24 * 36e5;

async function toggleWatch(symbol: string, watched: boolean) {
  if (watched) await api.del(`/api/watchlist/${encodeURIComponent(symbol)}`);
  else await api.post("/api/watchlist", { symbol });
  await refresh("/api/stocks", "/api/watchlist");
}

function Overview({ market }: { market: string }) {
  const status = useApi("/api/market-status");
  const indices = useApi("/api/indices", { every: 300_000 });
  const breadth = useApi(`/api/market-breadth?market=${market}`, { every: 300_000, keep: true });
  const closed = Object.entries<Json>(status.data?.markets ?? {}).filter(([, s]) => !s.open);
  return (
    <>
      {closed.length > 0 && <Alert>{closed.map(([code, s]) => `${country(code)} market closed (${s.reason})`).join(" · ")}</Alert>}
      <Async q={indices} rows={2} quiet>{(d) => d.indices?.length ? <Stats items={d.indices.map((r: Json) => [r.name, Number(r.price).toLocaleString(), <Change value={r.change_pct} />])} /> : null}</Async>
      <Async q={breadth} rows={2} quiet>{(d) => (
        <Stats items={[["Above 50-day average", pct(d.pct_above_sma50)], ["Above 200-day average", pct(d.pct_above_sma200)], ["Advancing today", pct(d.pct_advancers_today)], ["Average RSI(14)", d.avg_rsi_14]]} />
      )}</Async>
    </>
  );
}

function StockTable({ market, setMarket }: { market: string; setMarket: (m: string) => void }) {
  const [params] = useSearchParams();
  const [q, setQ] = useState(params.get("q") ?? "");
  useEffect(() => { const next = params.get("q"); if (next !== null) setQ(next); }, [params]);
  const [sort, setSort] = useState("change_pct");
  const [watchedOnly, setWatchedOnly] = useState(false);
  const [group, setGroup] = useState("");
  const query = useDeferredValue(q);
  const groups = useApi("/api/watchlist/groups");
  const url = watchedOnly ? "/api/watchlist" : `/api/stocks?q=${encodeURIComponent(query)}&sort=${sort}&market=${market}`;
  const list = useApi(url, { every: 10_000, keep: true });
  const rows = useMemo(() => {
    let out: Json[] = Array.isArray(list.data) ? list.data : [];
    if (watchedOnly && market !== "ALL") out = out.filter((r) => r.country === market);
    const members = groups.data?.find((g: Json) => String(g.id) === group)?.symbols;
    return members ? out.filter((r) => members.includes(r.symbol)) : out;
  }, [list.data, groups.data, group, watchedOnly, market]);

  return (
    <Section title="All stocks" actions={
      <Action run={async () => `Options refreshed for ${plural((await api.post(`/api/options/refresh-all?market=${market}`)).updated_symbols, "symbol")}.`}>Refresh options (IV)</Action>
    }>
      <Toolbar>
        <Input type="search" aria-label="Search stocks" placeholder="Symbol or company" className="w-56" value={q} onChange={(e) => setQ(e.target.value)} />
        <MarketSelect value={market} onValue={setMarket} />
        <Select aria-label="Sort by" className="w-40" options={SORTS} value={sort} onValue={setSort} />
        {!!groups.data?.length && <Select aria-label="Watchlist group" className="w-44" options={[["", "All groups"], ...groups.data.map((g: Json) => [g.id, `${g.name} (${g.symbols.length})`])]} value={group} onValue={setGroup} />}
        <Check label="Watchlist only" checked={watchedOnly} onChange={setWatchedOnly} />
      </Toolbar>
      <Async q={list} rows={8}>{() => (
        <DataTable key={`${query}|${sort}|${market}|${group}|${watchedOnly}`} rows={rows} empty="No stocks match." columns={[
          { head: <span className="sr-only">Watchlist</span>, cell: (r) => {
            const watched = watchedOnly || r.watched;
            return (
              <Button size="icon" variant="ghost" className="size-7" aria-label={`${watched ? "Remove" : "Add"} ${r.symbol} ${watched ? "from" : "to"} watchlist`} aria-pressed={!!watched}
                onClick={() => toggleWatch(r.symbol, !!watched).catch((e: Error) => toast.error(e.message))}>
                <Star className={watched ? "fill-warning text-warning" : "text-muted-foreground"} />
              </Button>
            );
          } },
          { head: "Symbol", cell: (r) => <span className="inline-flex items-center gap-2"><Sym s={r.symbol} />{r.real && Date.now() - +new Date(r.updated_at) > DAY && <Badge variant="warning">stale</Badge>}</span> },
          { head: "Company", cell: (r) => <span className="block max-w-56 truncate">{r.name}</span> },
          { head: "Market", cell: (r) => country(r.country) },
          { head: "Price", cell: (r) => money(r.price, r.currency) },
          { head: "Change", cell: (r) => <Change value={r.change} suffix="" /> },
          { head: "%", cell: (r) => <Change value={r.change_pct} /> },
          { head: "ATM IV", cell: (r) => pct(r.atm_iv_pct) },
          { head: "20-day trend", cell: (r) => <div className="w-28"><Canvas label={`${r.symbol} 20-day trend`} height={28} deps={[r.sparkline, r.change]} draw={(c) => drawSparkline(c, r.sparkline, r.change >= 0)} /></div> },
        ]} />
      )}</Async>
    </Section>
  );
}

function Watchlist() {
  const [group, setGroup] = useState("");
  const groups = useApi("/api/watchlist/groups");
  const digest = useApi(`/api/watchlist/digest${group ? `?group_id=${group}` : ""}`, { every: 60_000 });
  const options: Option[] = (groups.data ?? []).map((g: Json) => [g.id, g.name]);
  return (
    <Section title="My watchlist" description="Star a stock below to add it here." actions={options.length > 0 && <Select aria-label="Watchlist group" className="w-44" options={[["", "Whole watchlist"], ...options]} value={group} onValue={setGroup} />}>
      <Async q={digest}>{(rows: Json[]) => {
        const by = [...rows].sort((a, b) => b.day_change_pct - a.day_change_pct);
        return (
          <>
            {rows.length > 0 && <Muted>
              {rows.filter((r) => r.day_change_pct > 0).length} of {rows.length} advancing. Best {by[0].symbol} {signed(by[0].day_change_pct, "%")}, worst {by.at(-1)!.symbol} {signed(by.at(-1)!.day_change_pct, "%")}.
            </Muted>}
            <DataTable rows={rows} empty="No stocks on your watchlist yet." columns={[
              { head: "Symbol", cell: (r) => <Sym s={r.symbol} /> },
              { head: "Price", cell: (r) => money(r.price, r.currency) },
              { head: "Today", cell: (r) => <Change value={r.day_change_pct} /> },
              { head: "30-day forecast", cell: (r) => <Change value={r.change_pct_30d} /> },
              { head: "Signal", cell: (r) => <Signal value={r.signal} /> },
              { head: "Timeframes", cell: (r) => r.mtf_alignment ? `${r.mtf_alignment} (${r.mtf_score})` : "—" },
              { head: "News", cell: (r) => r.news_sentiment ?? "—" },
              { head: "IV", cell: (r) => r.atm_iv_pct == null ? "—" : `${r.atm_iv_pct}%${r.iv_percentile_pct != null ? ` (${r.iv_percentile_pct}p)` : ""}` },
              { head: "Analyst upside", cell: (r) => <Change value={r.target_upside_pct} /> },
              { head: "Nearest alert", cell: (r) => r.nearest_alert ? `${r.nearest_alert.condition} ${money(r.nearest_alert.target_price, r.currency)} (${signed(r.nearest_alert.distance_pct, "%")})` : "—" },
            ]} />
          </>
        );
      }}</Async>
      <details className="border-t pt-4">
        <summary className="cursor-pointer font-medium">Manage groups and import</summary>
        <div className="mt-4 grid gap-6 md:grid-cols-3">
          <ApiForm submit="Create group" variant="outline" reset className="grid-cols-1 sm:grid-cols-1 lg:grid-cols-1" onSubmit={async ({ name }) => { await api.post("/api/watchlist/groups", { name: name.trim() }); await refresh("/api/watchlist/groups"); return `Group “${name}” created.`; }}>
            <TextField label="New group" name="name" required />
          </ApiForm>
          <ApiForm submit="Add to group" variant="outline" reset className="grid-cols-2 sm:grid-cols-2 lg:grid-cols-2" onSubmit={async ({ group_id, symbol }) => { const s = symbol.trim().toUpperCase(); await api.post(`/api/watchlist/groups/${group_id}/members`, { symbol: s }); await refresh("/api/watchlist"); return `Added ${s}.`; }}>
            <SelectField label="Group" name="group_id" options={options} required />
            <SymbolField />
          </ApiForm>
          <ApiForm submit="Import" variant="outline" reset className="grid-cols-1 sm:grid-cols-1 lg:grid-cols-1" onSubmit={async (_, form) => {
            const file = (form.elements.namedItem("csv") as HTMLInputElement).files![0];
            const out = await api.post("/api/watchlist/import", { csv: await file.text() });
            await refresh("/api/watchlist", "/api/stocks");
            return `Imported ${plural(out.added, "symbol")}${out.unknown.length ? `; unknown: ${out.unknown.join(", ")}` : ""}.`;
          }}>
            <Field label="Watchlist CSV"><Input type="file" name="csv" accept=".csv,text/csv" required /></Field>
          </ApiForm>
        </div>
      </details>
    </Section>
  );
}

function News() {
  const q = useApi("/api/trending-news?days=7");
  return (
    <Section title="Trending headlines, last 7 days" actions={<Action run={async () => { const d = await api.post("/api/news/refresh-all"); await refresh("/api/trending-news"); return `Headlines refreshed for ${plural(d.updated_symbols, "symbol")}.`; }}>Refresh headlines</Action>}>
      <Async q={q}>{(d) => <DataTable rows={(d.trending ?? []).slice(0, 6)} empty="No recent headlines cached yet." columns={[
        { head: "Symbol", cell: (r) => <Sym s={r.symbol} /> }, { head: "Headlines", cell: (r) => r.mentions }, { head: "Sentiment", cell: (r) => <Change value={r.avg_sentiment} suffix="" /> },
        { head: "Latest", cell: (r) => r.latest_title, className: "min-w-64 whitespace-normal" },
      ]} />}</Async>
    </Section>
  );
}

function Earnings() {
  const q = useApi("/api/earnings/upcoming?days=30");
  return (
    <Section title="Upcoming earnings, next 30 days">
      <Async q={q}>{(d) => <DataTable rows={(d.upcoming ?? []).slice(0, 8)} empty="No earnings in the next 30 days." columns={[
        { head: "Symbol", cell: (r) => <Sym s={r.symbol} /> }, { head: "Date", cell: (r) => r.next_date }, { head: "In", cell: (r) => `${r.days_to}d` }, { head: "EPS estimate", cell: (r) => r.eps_estimate ?? "—" },
      ]} />}</Async>
    </Section>
  );
}

export function SectorRotation({ market }: { market: string }) {
  const code = market === "US" ? "US" : "IN";
  const q = useApi(`/api/sector-rotation?market=${code}`);
  return (
    <Section title={`Sector rotation, ${country(code)}`} description="Relative strength (across, 100 is average) against its momentum (up). Leading sectors sit top right, lagging ones bottom left.">
      <Async q={q}>{(d) => d.sectors?.length ? <Canvas label="Sector rotation chart" height={360} deps={[d]} draw={(c) => drawRRG(c, d.sectors)} /> : <Muted>No sector data for this market.</Muted>}</Async>
    </Section>
  );
}

export function Flows() {
  const q = useApi("/api/market-flows?days=30");
  return (
    <Section title="FII and DII flows, last 30 days">
      <Async q={q} quiet>{(d) => {
        const last = d.flows?.at(-1);
        if (!last) return <Muted>Flow data is unavailable from NSE right now.</Muted>;
        const cr = (v: number) => <Change value={v}>{signed(v, " cr")}</Change>;
        const items: StatItem[] = [["FII net", cr(d.fii_net_total)], ["DII net", cr(d.dii_net_total)], [`Latest, ${last.date}`, <>FII {cr(last.fii_net)} · DII {cr(last.dii_net)}</>]];
        return <Stats items={items} />;
      }}</Async>
    </Section>
  );
}

export default function Market() {
  const [market, setMarket] = useState("ALL");
  return (
    <Page title="Market">
      <Overview market={market} />
      <Watchlist />
      <StockTable market={market} setMarket={setMarket} />
      <div className="grid gap-5 lg:grid-cols-2"><News /><Earnings /></div>
      <SectorRotation market={market} />
      <Flows />
    </Page>
  );
}
