import { Async, DataTable, Page, Section, Stats, Sym } from "@/components/shared";
import { Badge } from "@/components/ui/badge";
import { useApi } from "@/lib/api";
import { country, dateTime } from "@/lib/format";

export default function DataQuality() {
  const q = useApi("/api/data-quality");
  return (
    <Page title="Data quality" description={q.data && `Mode: ${q.data.mode}. Generated ${dateTime(q.data.generated_at)}.`}>
      <Async q={q} rows={10}>{({ summary: s, rows }) => <>
        <Stats items={[["Symbols", s.symbols], ["Real / simulated", `${s.real} / ${s.simulated}`], ["With fundamentals", s.with_fundamentals], ["With earnings", s.with_earnings], ["With cached prices", s.with_price_cache], ["Average history", `${s.avg_history_days} days`], ["Stale prices", s.stale_prices], ["Suspicious jumps", s.absurd_jumps], ["Missing EOD days", s.missing_bhavcopy_days]]} />
        <Section title="By symbol"><DataTable rows={rows} columns={[
          { head: "Symbol", cell: (r) => <Sym s={r.symbol} /> }, { head: "Company", cell: (r) => <span className="block max-w-52 truncate">{r.name}</span> }, { head: "Market", cell: (r) => country(r.country) }, { head: "Sector", cell: (r) => r.sector },
          { head: "Source", cell: (r) => r.real ? "Upstox" : "Simulated" }, { head: "History", cell: (r) => `${r.history_days} days` }, { head: "Last date", cell: (r) => r.last_date ?? "—" }, { head: "Price cache", cell: (r) => r.price_cached ? `${r.source_age_hours}h old` : "—" },
          { head: "Flags", cell: (r) => r.quality_flags.length ? <Badge variant="warning">{r.quality_flags.join(", ")}</Badge> : "—" }, { head: "Fundamentals", cell: (r) => r.fundamentals_cached ? "Yes" : "—" }, { head: "Earnings", cell: (r) => r.earnings_cached ? "Yes" : "—" },
        ]} /></Section>
      </>}</Async>
    </Page>
  );
}
