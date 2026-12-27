import { useState } from "react";
import { Action, ApiForm, Async, Change, DataTable, DownloadLink, Field, HORIZONS, num, NumField, Page, Section, Select, Signal, Stats, Sym, SymbolField, type StatItem } from "@/components/shared";
import { Canvas } from "@/components/shared/canvas";
import { Input } from "@/components/ui/input";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { api, refresh, useApi, type Json } from "@/lib/api";
import { drawDonut } from "@/lib/charts/panels";
import { money, pct, plural, signed } from "@/lib/format";
import { PaperTab } from "./PaperTab";
import { RiskTab } from "./RiskTab";
import { TaxTab } from "./TaxTab";

export const groups = (d: Json): [string, Json][] => Object.entries(d?.by_currency ?? {});
const reload = () => refresh("/api/portfolio");

function Holdings({ q }: { q: ReturnType<typeof useApi> }) {
  return (
    <Section title="Holdings" actions={<DownloadLink href="/api/reports/portfolio.csv">Download CSV</DownloadLink>}>
      <Async q={q}>{(p) => <DataTable rows={p.holdings} empty="No holdings yet. Add one below." columns={[
        { head: "Symbol", cell: (h) => <Sym s={h.symbol} /> }, { head: "Quantity", cell: (h) => h.qty }, { head: "Average price", cell: (h) => money(h.avg_buy_price, h.currency) }, { head: "Price", cell: (h) => money(h.price, h.currency) }, { head: "Value", cell: (h) => money(h.value, h.currency) },
        { head: "Profit/loss", cell: (h) => <Change value={h.pnl}>{signed(h.pnl)} ({signed(h.pnl_pct, "%")})</Change> }, { head: "Weight", cell: (h) => pct(h.weight_pct) },
        { head: "", cell: (h) => <Action size="sm" confirm={`Remove ${h.symbol} from your portfolio?`} run={async () => { await api.del(`/api/portfolio/${encodeURIComponent(h.symbol)}`); await reload(); return `${h.symbol} removed.`; }}>Remove</Action> },
      ]} />}</Async>
      <div className="border-t pt-4">
        <ApiForm submit="Add holding" reset onSubmit={async (v) => { await api.post("/api/portfolio", { symbol: v.symbol.trim().toUpperCase(), qty: num(v.qty), buy_price: num(v.buy_price) ?? null }); await reload(); return "Holding added."; }}><SymbolField /><NumField label="Quantity" name="qty" min={0} required /><NumField label="Buy price (optional)" name="buy_price" min={0} placeholder="Market price" /></ApiForm>
      </div>
    </Section>
  );
}

function Allocation() {
  const sectors = useApi("/api/portfolio/sector-allocation");
  const health = useApi("/api/portfolio/health");
  const spread = useApi("/api/portfolio/diversification");
  const items: StatItem[] = [
    ...groups(health.data).map(([c, g]): StatItem => [`${c} concentration`, g.label, `${g.effective_positions} effective positions, largest ${g.top_holding.symbol} ${g.top_holding.weight_pct}%`]),
    ...groups(spread.data).map(([c, g]): StatItem => [`${c} diversification benefit`, pct(g.diversification_benefit_pct), `average correlation ${g.avg_pairwise_correlation ?? "—"}`]),
  ];
  return (
    <Section title="Allocation">
      {items.length > 0 && <Stats items={items} />}
      <Async q={sectors}>{(d) => {
        const first = Object.values<Json>(d.by_currency ?? {})[0];
        const rows: Json[] = d.combined_usd?.length ? d.combined_usd : first ? Object.values<Json>(first).sort((a, b) => b.value - a.value) : [];
        return <div className="grid items-center gap-6 sm:grid-cols-[12rem_1fr]">
          {rows.length > 0 && <div className="mx-auto w-48"><Canvas square label="Sector allocation" deps={[d]} draw={(c) => drawDonut(c, rows)} /></div>}
          <DataTable rows={rows} rowKey={(r) => r.sector} empty="No holdings yet." columns={[{ head: "Sector", cell: (r) => r.sector }, { head: "Weight", cell: (r) => pct(r.weight_pct) }]} />
        </div>;
      }}</Async>
    </Section>
  );
}

function Forecast() {
  const [horizon, setHorizon] = useState("30");
  const q = useApi(`/api/portfolio/forecast?horizon=${horizon}`, { every: 60_000, keep: true });
  return (
    <Section title="Forecast" description={q.data?.disclaimer ?? "Currencies are never mixed."} actions={<Select aria-label="Horizon" className="w-32" options={HORIZONS} value={horizon} onValue={setHorizon} />}>
      <Async q={q}>{(f) => <>
        <Stats items={Object.values<Json>(f.by_currency ?? {}).map((b) => [`${b.currency} in ${plural(Number(horizon), "day")}`, money(b.predicted_value, b.currency), <><Change value={b.change_pct} />, range {money(b.low_value, b.currency)} – {money(b.high_value, b.currency)}</>])} />
        <DataTable rows={f.holdings ?? []} empty="No holdings to forecast yet." columns={[{ head: "Symbol", cell: (h) => <Sym s={h.symbol} /> }, { head: "Quantity", cell: (h) => h.qty }, { head: "Now", cell: (h) => money(h.price, h.currency) }, { head: "Predicted", cell: (h) => money(h.predicted_price, h.currency) }, { head: "Change", cell: (h) => <Change value={h.change_pct} /> }, { head: "Forecast value", cell: (h) => money(h.predicted_value, h.currency) }, { head: "Range", cell: (h) => `${money(h.low_value, h.currency)} – ${money(h.high_value, h.currency)}` }, { head: "Signal", cell: (h) => <><Signal value={h.signal} /> ({h.confidence})</> }]} />
      </>}</Async>
    </Section>
  );
}

function ImportExport() {
  const file = (form: HTMLFormElement) => (form.elements.namedItem("file") as HTMLInputElement).files![0];
  const one = "grid-cols-1 sm:grid-cols-1 lg:grid-cols-1";
  return (
    <Section title="Import and export" actions={<DownloadLink href="/api/export">Export all data</DownloadLink>}>
      <div className="grid gap-6 sm:grid-cols-2">
        <ApiForm submit="Import broker file" variant="outline" reset className={one} onSubmit={async (_, form) => {
          const f = file(form);
          const body = /\.xlsx$/i.test(f.name) ? new FormData(form) : { csv: await f.text() };
          const d = await api.post("/api/portfolio/import-csv", body);
          await reload();
          return `Imported ${plural(d.imported, "holding")}, skipped ${d.skipped}${d.unknown.length ? `, unknown: ${d.unknown.join(", ")}` : ""}.`;
        }}><Field label="Broker file (CSV or Excel)"><Input type="file" name="file" accept=".csv,.xlsx,text/csv" required /></Field></ApiForm>
        <ApiForm submit="Import export file" variant="outline" reset className={one} onSubmit={async (_, form) => {
          let data: Json;
          try { data = JSON.parse(await file(form).text()); } catch { throw new Error("That file is not valid JSON."); }
          const d = await api.post("/api/import", data);
          await refresh("/api/");
          return `Imported ${d.watchlist_added} watchlist, ${d.holdings_imported} holdings, ${d.alerts_imported} alerts, ${d.presets_imported} presets. Skipped ${d.skipped}.`;
        }}><Field label="Stock Tracker export (JSON)"><Input type="file" name="file" accept="application/json" required /></Field></ApiForm>
      </div>
    </Section>
  );
}

export default function Portfolio() {
  const q = useApi("/api/portfolio", { every: 5000 });
  const i18n = useApi("/api/i18n");
  const t = i18n.data;
  const save = (key: string) => async (value: string) => { await api.put("/api/account/settings", { [key]: value }); await refresh("/api/i18n", "/api/account/settings", "/api/portfolio"); };
  return (
    <Page title={t?.strings["portfolio.title"] ?? "Portfolio"} actions={t && <>
      <Select aria-label={t.strings["common.language"]} className="w-32" options={[["en", "English"], ["hi", "हिन्दी"], ["es", "Español"]]} value={t.locale} onValue={save("locale")} />
      <Select aria-label={t.strings["common.currency"]} className="w-24" options={t.supported_currencies} value={t.currency} onValue={save("display_currency")} />
    </>}>
      <Async q={q} rows={2}>{(p) => {
        const mixed = p.total_value_inr != null, c = p.holdings[0]?.currency;
        const single = new Set(p.holdings.map((h: Json) => h.currency)).size <= 1;
        return <Stats items={[
          ...(single ? [["Total value", money(p.total_value, c)], ["Total cost", money(p.total_cost, c)]] as StatItem[] : []),
          single && ["Profit/loss", <Change value={p.total_pnl}>{signed(p.total_pnl)} ({signed(p.total_pnl_pct, "%")})</Change>], mixed && ["Total in INR", money(p.total_value_inr, "INR")], mixed && ["Total in USD", money(p.total_value_usd, "USD"), `1 USD = ${p.fx_rate_usdinr} INR`],
        ]} />;
      }}</Async>
      <Tabs defaultValue="holdings">
        <TabsList>{[["holdings", "Holdings"], ["risk", "Risk and backtest"], ["paper", "Paper trading"], ["tax", "Income and tax"]].map(([v, l]) => <TabsTrigger key={v} value={v}>{l}</TabsTrigger>)}</TabsList>
        <TabsContent value="holdings"><Holdings q={q} /><Forecast /><Allocation /><ImportExport /></TabsContent>
        <TabsContent value="risk"><RiskTab /></TabsContent><TabsContent value="paper"><PaperTab /></TabsContent><TabsContent value="tax"><TaxTab /></TabsContent>
      </Tabs>
    </Page>
  );
}
