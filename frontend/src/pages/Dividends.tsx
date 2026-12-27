import { useState } from "react";
import { Action, Async, DataTable, NumField, Page, Section, Sym, type Column } from "@/components/shared";
import { api, refresh, useApi } from "@/lib/api";
import { country, plural } from "@/lib/format";

export const DIVIDEND_COLUMNS: Column[] = [
  { head: "Symbol", cell: (r) => <Sym s={r.symbol} /> }, { head: "Company", cell: (r) => r.name }, { head: "Market", cell: (r) => country(r.country) }, { head: "Ex-date", cell: (r) => r.ex_date },
  { head: "In", cell: (r) => `${r.days_to_ex}d` }, { head: "Payment", cell: (r) => r.payment_date ?? "—" }, { head: "Rate", cell: (r) => r.dividend_rate ?? "—" },
];

export default function Dividends() {
  const [days, setDays] = useState("90");
  const q = useApi(`/api/dividends/upcoming?days=${days || 90}`, { keep: true });
  return (
    <Page title="Dividend calendar" description="Upcoming ex-dividend dates.">
      <Section title="Upcoming ex-dates" actions={<Action run={async () => { const d = await api.post("/api/dividends/refresh"); await refresh("/api/dividends"); return `Updated ${plural(d.updated, "symbol")}.`; }}>Refresh all</Action>}>
        <NumField label="Within days" className="w-32" min={0} value={days} onChange={(e) => setDays(e.target.value)} />
        <Async q={q}>{(d) => <DataTable rows={d.upcoming ?? []} empty="No ex-dates in this window. Refresh to fetch dates." columns={DIVIDEND_COLUMNS} />}</Async>
      </Section>
    </Page>
  );
}
