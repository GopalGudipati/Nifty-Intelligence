import { useState } from "react";
import { Action, Async, DataTable, NumField, Page, Section, Sym, type Column } from "@/components/shared";
import { api, refresh, useApi } from "@/lib/api";
import { country } from "@/lib/format";

export const EARNINGS_COLUMNS: Column[] = [
  { head: "Symbol", cell: (r) => <Sym s={r.symbol} /> }, { head: "Company", cell: (r) => r.name }, { head: "Market", cell: (r) => country(r.country) }, { head: "Date", cell: (r) => r.next_date }, { head: "In", cell: (r) => `${r.days_to}d` },
  { head: "EPS estimate", cell: (r) => r.eps_estimate ?? "—" }, { head: "Streak", cell: (r) => r.eps_surprise_streak > 0 ? `${r.eps_surprise_streak} beats` : r.eps_surprise_streak < 0 ? `${-r.eps_surprise_streak} misses` : "—" },
];

export default function EarningsCalendar() {
  const [days, setDays] = useState("90");
  const q = useApi(`/api/earnings/upcoming?days=${days || 90}`, { keep: true });
  return (
    <Page title="Earnings calendar" description="Upcoming results dates, soonest first.">
      <Section title="Upcoming earnings" actions={<Action run={async () => { await api.post("/api/earnings/refresh?market=ALL"); await refresh("/api/earnings"); return "Earnings dates refreshed."; }}>Refresh all</Action>}>
        <NumField label="Within days" className="w-32" min={0} value={days} onChange={(e) => setDays(e.target.value)} />
        <Async q={q}>{(d) => <DataTable rows={d.upcoming ?? []} empty="No earnings in this window. Refresh to fetch dates." columns={EARNINGS_COLUMNS} />}</Async>
      </Section>
    </Page>
  );
}
