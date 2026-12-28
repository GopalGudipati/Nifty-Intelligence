import { useMemo, useState } from "react";
import { Async, Change, DataTable, DownloadLink, MarketSelect, Page, Section, Segmented, Select, Signal, Sym } from "@/components/shared";
import { useApi, type Json } from "@/lib/api";
import { country, money, pct } from "@/lib/format";

export default function Predictions() {
  const [market, setMarket] = useState("US"); // all markets takes many minutes on a cold server
  const [horizon, setHorizon] = useState("30");
  const [sort, setSort] = useState("change_pct");
  const q = useApi(`/api/predictions?market=${market}&horizon=${horizon}`);
  const rows = useMemo(() => [...(q.data?.predictions ?? [])].sort((a: Json, b: Json) =>
    a[sort] == null ? (b[sort] == null ? 0 : 1) : b[sort] == null ? -1 : b[sort] - a[sort]), [q.data, sort]);
  return (
    <Page title="Predictions" description="Blend of several statistical models, weighted by how well each did on past data. Ranges are 80%. An estimate, not financial advice."
      actions={<DownloadLink href={`/api/reports/predictions.csv?market=${market}&horizon=${horizon}`}>Download CSV</DownloadLink>}>
      <Section title={`Forecasts, ${horizon}-day horizon`} actions={<>
        <MarketSelect value={market} onValue={setMarket} />
        <Segmented label="Horizon" options={[["1", "1d"], ["7", "7d"], ["30", "30d"], ["90", "90d"]]} value={horizon} onValue={setHorizon} />
        <Select aria-label="Sort by" className="w-48" value={sort} onValue={setSort} options={[["change_pct", "Sort: predicted %"], ["sector_relative_change_pct", "Sort: vs sector"], ["price", "Sort: price"], ["atm_iv_pct", "Sort: ATM IV"]]} />
      </>}>
        <Async q={q} rows={10}>{() => <DataTable key={`${market}${horizon}${sort}`} rows={rows} empty="No forecasts for this market." columns={[
          { head: "Symbol", cell: (r) => <Sym s={r.symbol} /> }, { head: "Company", cell: (r) => <span className="block max-w-52 truncate">{r.name}</span> }, { head: "Market", cell: (r) => country(r.country) },
          { head: "Now", cell: (r) => money(r.price, r.currency) }, { head: "Predicted", cell: (r) => money(r.predicted_price, r.currency) }, { head: "Change", cell: (r) => <Change value={r.change_pct} /> },
          { head: "Vs sector", cell: (r) => <Change value={r.sector_relative_change_pct} /> }, { head: "80% range", cell: (r) => `${money(r.low, r.currency)} – ${money(r.high, r.currency)}` },
          { head: "Signal", cell: (r) => <Signal value={r.signal} /> }, { head: "Confidence", cell: (r) => r.confidence }, { head: "Past accuracy", cell: (r) => pct(r.directional_accuracy_pct) },
          { head: "ATM IV", cell: (r) => pct(r.atm_iv_pct) }, { head: "Source", cell: (r) => r.real ? "Upstox" : "Simulated" },
        ]} />}</Async>
      </Section>
    </Page>
  );
}
