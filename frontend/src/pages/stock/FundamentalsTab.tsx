import { Action, Async, Change, DataTable, Muted, Section, Stats, Sym, type Column } from "@/components/shared";
import { Canvas } from "@/components/shared/canvas";
import { api, refresh, useApi, type Json } from "@/lib/api";
import { drawRatioTrend } from "@/lib/charts/panels";
import { compact, dateTime, money, moneyCompact, pct, signed } from "@/lib/format";

function EarningsHistory({ path }: { path: string }) {
  const events = useApi(`${path}/earnings-events`);
  const surprises = useApi(`${path}/earnings-surprises`);
  const by = new Map<string, number>((surprises.data?.surprises ?? []).map((s: Json) => [s.date, s.surprise_pct]));
  return (
    <Section title="Earnings reactions">
      <Async q={events}>{(d) => {
        const all: Json[] = d.events ?? [], st = d.stats;
        const drift = (keep: (s: number) => boolean) => { const v = all.filter((e) => e.drift5_pct != null && by.get(e.date) != null && keep(by.get(e.date)!)).map((e) => e.drift5_pct); return v.length ? v.reduce((a, b) => a + b, 0) / v.length : null; };
        return <>
          {st?.count > 0 && <Stats items={[["Average reaction", <Change value={st.avg_reaction_pct} />], ["Average size of move", pct(st.avg_abs_reaction_pct)], ["Average 5-day drift", <Change value={st.avg_drift5_pct} />], ["Positive reactions", pct(st.positive_rate_pct), `${st.count} events`], ["Drift after a beat", <Change value={drift((s) => s > 0)} />], ["Drift after a miss", <Change value={drift((s) => s < 0)} />]]} />}
          <DataTable rows={all.slice(-8).reverse()} rowKey={(e) => e.date} empty="No past earnings from the provider." columns={[{ head: "Date", cell: (e) => e.date }, { head: "EPS surprise", cell: (e) => <Change value={by.get(e.date)} /> }, { head: "Reaction", cell: (e) => <Change value={e.reaction_pct} /> }, { head: "5-day drift", cell: (e) => <Change value={e.drift5_pct} /> }]} />
        </>;
      }}</Async>
    </Section>
  );
}

export function FundamentalsTab({ symbol, currency }: { symbol: string; currency: string }) {
  const path = `/api/stocks/${encodeURIComponent(symbol)}`;
  const f = useApi(`${path}/fundamentals`);
  const dividend = useApi(`${path}/dividend`);
  const fin = useApi(`${path}/financials`);
  const quarterly = useApi(`${path}/quarterly`);
  const actions = useApi(`${path}/corporate-actions`);
  const insider = useApi(`${path}/insider`);
  const holders = useApi(`${path}/holders`);
  const peers = useApi(`${path}/peer-comparison`);
  const segments = useApi(`${path}/segments`);
  const m = (v: number | null) => moneyCompact(v, currency);
  const statement: Column[] = [{ head: "Date", cell: (r) => r.date }, { head: "Revenue", cell: (r) => m(r.revenue) }, { head: "Net income", cell: (r) => m(r.net_income) }, { head: "Total debt", cell: (r) => m(r.total_debt) }, { head: "Cash", cell: (r) => m(r.cash) }, { head: "Equity", cell: (r) => m(r.equity) }];
  const refetch = (...parts: string[]) => async () => { for (const p of parts) await api.post(`${path}/${p}/refresh`); await refresh(path); return "Updated."; };
  return <>
    <Section title="Key figures" actions={<Action run={refetch("fundamentals")}>Refresh</Action>}>
      <Async q={f}>{(d) => <>
        <Stats items={[["Market cap", m(d.market_cap)], ["P/E ratio", d.pe_ratio, d.pe_percentile != null && `percentile ${d.pe_percentile}`], ["Dividend yield", pct(d.dividend_yield)], ["Next ex-dividend", dividend.data?.ex_date, dividend.data?.ex_date && `in ${dividend.data.days_to_ex} days`],
          ["Analyst target", money(d.target_mean, currency), d.target_upside_pct != null && signed(d.target_upside_pct, "%")], ["Analyst rating (1 to 5)", d.recommendation_mean, !!d.analyst_count && `${d.analyst_count} analysts`],
          d.return_on_equity_pct != null && ["Return on equity", pct(d.return_on_equity_pct)], d.debt_to_equity != null && ["Debt/equity", d.debt_to_equity], d.revenue_growth_pct != null && ["Revenue growth", <Change value={d.revenue_growth_pct} />],
          d.gross_margin_pct != null && ["Gross margin", pct(d.gross_margin_pct)], d.operating_margin_pct != null && ["Operating margin", pct(d.operating_margin_pct)], d.profit_margin_pct != null && ["Profit margin", pct(d.profit_margin_pct)], d.industry && ["Industry", d.industry]]} />
        <Muted>{d.cached ? `Fetched ${dateTime(d.fetched_at)}.` : "Not fetched yet. Cached fundamentals will appear here when available."}</Muted>
      </>}</Async>
    </Section>
    <Section title="Financial statements" actions={<Action run={refetch("financials")}>Refresh</Action>}>
      <Async q={fin}>{(d) => { const sh = d.shareholding?.at(-1); return <>
        <DataTable rows={(d.financials ?? []).slice(-5).reverse()} rowKey={(r) => r.date} empty="No annual statements yet." columns={statement} />
        {d.financials?.length > 1 && <><Canvas label="Return on equity and debt to equity" height={140} deps={[d]} draw={(c) => drawRatioTrend(c, d.financials)} /><Muted>Yearly return on equity (blue) and debt to equity (orange), each on its own scale.</Muted></>}
        {sh && <Stats items={[[`Promoters, ${sh.quarter}`, pct(sh.promoter_pct)], ["FII", pct(sh.fii_pct)], ["DII", pct(sh.dii_pct)], ["Public", pct(sh.public_pct)]]} />}
      </>; }}</Async>
      <p className="font-medium">Quarterly</p>
      <Async q={quarterly}>{(d) => <DataTable rows={(d.quarterly ?? []).slice(-6).reverse()} rowKey={(r) => r.date} empty="No quarterly statements from the provider." columns={statement} />}</Async>
    </Section>
    <EarningsHistory path={path} />
    <Section title="Sector peers"><Async q={peers} quiet>{(d) => <><Muted>{d.sector}, {d.market_cap_band} market cap</Muted><DataTable rows={d.peers ?? []} columns={[{ head: "Symbol", cell: (r) => r.is_target ? <strong>{r.symbol}</strong> : <Sym s={r.symbol} /> }, ...(d.fields ?? []).map((x: Json): Column => ({ head: x.label, cell: (r) => r[x.key] ?? "—" }))]} /></>}</Async></Section>
    <Section title="Revenue by segment"><Async q={segments} quiet>{(d) => <DataTable rows={d.segments ?? []} rowKey={(s) => s.name} empty={d.message ?? "No segment breakdown for this symbol."} columns={[{ head: "Segment", cell: (s) => s.name }, { head: "Revenue", cell: (s) => compact(s.revenue) }, { head: "Share", cell: (s) => pct(s.share_pct) }]} />}</Async></Section>
    <div className="grid gap-5 lg:grid-cols-2">
      <Section title="Dividends and splits" actions={<Action run={refetch("corporate-actions")}>Refresh</Action>}><Async q={actions}>{(d) => <>
        <DataTable rows={(d.dividends ?? []).slice(-8).reverse()} rowKey={(r) => r.date} empty="No dividends from the provider." columns={[{ head: "Ex-date", cell: (r) => r.date }, { head: "Amount", cell: (r) => money(r.amount, currency) }]} />
        <DataTable rows={(d.splits ?? []).slice(-8).reverse()} rowKey={(r) => r.date} empty="No splits from the provider." columns={[{ head: "Split date", cell: (r) => r.date }, { head: "Ratio", cell: (r) => `${r.ratio}:1` }]} />
      </>}</Async></Section>
      <Section title="Insiders and holders" actions={<Action run={refetch("insider", "holders")}>Refresh</Action>}>
        <Async q={insider} quiet>{(d) => <DataTable rows={(d.transactions ?? []).slice(0, 10)} rowKey={(_, i) => i} empty="No insider trades from the provider." columns={[{ head: "Date", cell: (r) => r.date ?? "—" }, { head: "Insider", cell: (r) => r.insider ?? "—" }, { head: "Trade", cell: (r) => r.transaction ?? "—" }, { head: "Shares", cell: (r) => compact(r.shares) }, { head: "Value", cell: (r) => compact(r.value) }]} />}</Async>
        <Async q={holders} quiet>{(d) => <DataTable rows={(d.holders ?? []).slice(0, 10)} rowKey={(r) => r.holder} empty="No institutional holders from the provider." columns={[{ head: "Holder", cell: (r) => r.holder }, { head: "Shares", cell: (r) => compact(r.shares) }, { head: "% held", cell: (r) => r.pct_out ?? "—" }, { head: "Value", cell: (r) => compact(r.value) }]} />}</Async>
      </Section>
    </div>
  </>;
}
