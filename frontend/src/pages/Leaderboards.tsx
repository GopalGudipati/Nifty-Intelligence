import { useState } from "react";
import { Async, Change, DataTable, MarketSelect, Page, Section, Segmented, Sym } from "@/components/shared";
import { useApi, type Json } from "@/lib/api";
import { country, number } from "@/lib/format";

const Board = ({ rows }: { rows: Json[] }) => (
  <DataTable rows={rows} columns={[
    { head: "#", cell: (_, i) => i + 1 }, { head: "Symbol", cell: (r) => <Sym s={r.symbol} /> }, { head: "Company", cell: (r) => <span className="block max-w-48 truncate">{r.name}</span> },
    { head: "Market", cell: (r) => country(r.country) }, { head: "Sector", cell: (r) => r.sector }, { head: "Price", cell: (r) => number(r.price) }, { head: "Return", cell: (r) => <Change value={r.return_pct} /> },
  ]} />
);

export default function Leaderboards() {
  const [market, setMarket] = useState("ALL");
  const [h, setH] = useState("30");
  const q = useApi(`/api/leaderboards?market=${market}`, { keep: true });
  return (
    <Page title="Leaderboards" description="Strongest and weakest price moves." actions={<>
      <MarketSelect value={market} onValue={setMarket} />
      <Segmented label="Period" options={(q.data?.horizons ?? [1, 7, 30, 90]).map((x: number) => [String(x), `${x}d`])} value={h} onValue={setH} />
    </>}>
      <Async q={q} rows={10}>{(d) => (
        <div className="grid gap-5 xl:grid-cols-2">
          <Section title={`Top movers, ${h} days`}><Board rows={d.by_horizon[h]?.top ?? []} /></Section>
          <Section title={`Biggest laggards, ${h} days`}><Board rows={d.by_horizon[h]?.bottom ?? []} /></Section>
        </div>
      )}</Async>
    </Page>
  );
}
