import { useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Action, Async, DataTable, Page, Section, Select } from "@/components/shared";
import { api, qs, queryClient, useApi, type Json } from "@/lib/api";
import { number } from "@/lib/format";

export default function IndexOptions() {
  const [params, setParams] = useSearchParams();
  const name = (params.get("name") ?? "NIFTY").toUpperCase();
  const [provider, setProvider] = useState("yahoo");
  const [expiry, setExpiry] = useState("");
  const base = `/api/indices/${encodeURIComponent(name)}/options/chain`;
  const url = `${base}?${qs({ provider, expiry })}`;
  const q = useApi(url);
  const chain = q.data?.chain ?? {};
  const rows = useMemo(() => {
    const map = new Map<number, Json>();
    for (const c of chain.calls ?? []) map.set(c.strike, { strike: c.strike, call: c, put: {} });
    for (const p of chain.puts ?? []) map.set(p.strike, { strike: p.strike, call: {}, ...map.get(p.strike), put: p });
    return [...map.values()].sort((a, b) => a.strike - b.strike);
  }, [chain]);
  const expiries: string[] = chain.expiries ?? (chain.expiry ? [chain.expiry] : []);
  const d = q.data;
  return (
    <Page title="Index options" description="Call and put chains for major indices. Yahoo is delayed; Upstox uses your connected account and covers Indian indices." actions={<>
      <Select aria-label="Index" className="w-36" options={["NIFTY", "BANKNIFTY", "FINNIFTY", "SENSEX", "SPX", "NDX", "DJI", "VIX"]} value={name} onValue={(v) => { setExpiry(""); setParams({ name: v }, { replace: true }); }} />
      <Select aria-label="Data source" className="w-40" options={[["yahoo", "Yahoo Finance"], ["upstox", "Upstox"]]} value={provider} onValue={(v) => { setExpiry(""); setProvider(v); }} />
      {expiries.length > 0 && <Select aria-label="Expiry" className="w-36" options={expiries} value={chain.expiry} onValue={setExpiry} />}
      <Action run={async () => { queryClient.setQueryData([url], await api.post(url.replace("/chain?", "/chain/refresh?"))); return "Chain refreshed."; }}>Refresh chain</Action>
    </>}>
      <Section title={d?.name ?? name} description={d && [`Spot ${number(chain.current_price)}`, `expiry ${chain.expiry ?? "—"}`, chain.max_pain_strike != null && `max pain ${number(chain.max_pain_strike)}`, chain.pcr != null && `put/call ratio ${number(chain.pcr)}`, chain.fetched_at && `fetched ${chain.fetched_at}`].filter(Boolean).join(" · ")}>
        <Async q={q} rows={10}>{() => <DataTable rows={rows} rowKey={(r) => r.strike} empty="The provider returned no contracts for this expiry." columns={[
          { head: "Call last", cell: (r) => number(r.call.last_price) }, { head: "Call OI", cell: (r) => number(r.call.open_interest) }, { head: "Call OI change", cell: (r) => number(r.call.oi_change) }, { head: "Call IV %", cell: (r) => number(r.call.implied_volatility_pct) },
          { head: "Strike", cell: (r) => <strong>{number(r.strike)}</strong> },
          { head: "Put IV %", cell: (r) => number(r.put.implied_volatility_pct) }, { head: "Put OI change", cell: (r) => number(r.put.oi_change) }, { head: "Put OI", cell: (r) => number(r.put.open_interest) }, { head: "Put last", cell: (r) => number(r.put.last_price) },
        ]} />}</Async>
      </Section>
    </Page>
  );
}
