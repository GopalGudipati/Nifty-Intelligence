import { useState } from "react";
import { Async, Change, DataTable, Muted, Section, Segmented, Stats, Sym } from "@/components/shared";
import { useApi, type Json } from "@/lib/api";
import { money } from "@/lib/format";
import { groups } from "./Portfolio";

export function TaxTab() {
  const [place, setPlace] = useState("IN");
  const income = useApi("/api/portfolio/dividend-income");
  const buckets = useApi("/api/portfolio/tax-buckets");
  const gains = useApi(`/api/paper-trades/tax?jurisdiction=${place}`, { keep: true });
  const india = place === "IN";
  return <>
    <Section title="Dividend income (estimated)"><Async q={income}>{(d) => <>
      <Stats items={groups(d).map(([c, g]) => [`${c} per year`, money(g.annual_income, c)])} />
      <DataTable rows={groups(d).flatMap(([currency, g]) => g.upcoming.map((u: Json) => ({ ...u, currency })))} empty="No upcoming ex-dividend dates for your holdings." columns={[{ head: "Symbol", cell: (u) => <Sym s={u.symbol} /> }, { head: "Ex-date", cell: (u) => u.ex_date }, { head: "In", cell: (u) => `${u.days_to}d` }, { head: "Next income", cell: (u) => money(u.next_income, u.currency) }]} />
    </>}</Async></Section>
    <Section title="How long you have held" description="Short and long holding periods. Indicative only, not tax advice."><Async q={buckets}>{(d) => <DataTable rows={d.holdings ?? []} empty="No holdings." columns={[{ head: "Symbol", cell: (r) => <Sym s={r.symbol} /> }, { head: "Period", cell: (r) => r.bucket }, { head: "Bought", cell: (r) => r.bought_at ?? "Unknown" }, { head: "Cost", cell: (r) => money(r.cost, r.currency) }, { head: "Value", cell: (r) => money(r.value, r.currency) }, { head: "Unrealized gain", cell: (r) => <Change value={r.gain} suffix="" /> }]} />}</Async></Section>
    <Section title="Realized gains on paper trades" description="Matched first in, first out." actions={<Segmented label="Tax rules" options={[["IN", "India"], ["US", "US"]]} value={place} onValue={setPlace} />}><Async q={gains}>{(d) => <>
      <DataTable rows={Object.entries<Json>(d.by_period ?? {}).map(([period, b]) => ({ period, ...b }))} rowKey={(r) => r.period} empty="No closed trades yet." columns={[{ head: d.period_label ?? "Period", cell: (r) => r.period }, { head: india ? "Short term (STCG)" : "Short term", cell: (r) => india ? r.stcg : r.short_term }, { head: india ? "Long term (LTCG)" : "Long term", cell: (r) => india ? r.ltcg : r.long_term }, { head: "Total", cell: (r) => r.total_gain }]} />
      {d.wash_sale_flagged?.length > 0 && <Muted>{d.wash_sale_flagged.length} losses may be wash sales (bought again within 30 days).</Muted>}
      <Muted>{d.disclaimer}</Muted>
    </>}</Async></Section>
  </>;
}
