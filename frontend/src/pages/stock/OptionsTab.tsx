import { X } from "lucide-react";
import { useMemo, useState } from "react";
import { toast } from "sonner";
import { Action, Async, DataTable, Muted, Section, Segmented, Select, Stats, Toolbar, type Column } from "@/components/shared";
import { Canvas } from "@/components/shared/canvas";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api, qs, refresh, useApi, type Json } from "@/lib/api";
import { payoffAt, payoffAtTime, payoffBreakevens, type Leg } from "@/lib/charts/engine";
import { drawIvHistory, drawIvSkew, drawIvSurface, drawPayoff } from "@/lib/charts/panels";
import { money, number, pct, plural } from "@/lib/format";

const strikesOf = (chain: Json): number[] => [...new Set<number>([...(chain.calls ?? []), ...(chain.puts ?? [])].map((r: Json) => r.strike))].sort((a, b) => a - b);
const oi = (rows: Json[] = []) => rows.reduce((s, r) => s + (r.open_interest || 0), 0);

/** Values the payoff chart and its summary both need. */
function payoff(legs: Leg[], chain: Json) {
  const spot = chain.current_price, strikes = legs.map((l) => l.strike);
  const lo = Math.max(0, Math.min(...strikes, spot) * 0.7), hi = Math.max(...strikes, spot) * 1.3;
  const expiry = Date.parse(chain.expiry || "");
  const days = Number.isFinite(expiry) ? Math.max(0, Math.round((expiry - Date.now()) / 864e5)) : 30;
  const priced = (chain.calls ?? []).filter((c: Json) => c.implied_volatility_pct != null).sort((a: Json, b: Json) => Math.abs(a.strike - spot) - Math.abs(b.strike - spot));
  const iv = priced[0]?.implied_volatility_pct ?? 20;
  const xs = Array.from({ length: 201 }, (_, i) => lo + ((hi - lo) * i) / 200);
  const pts = xs.map((s) => [s, payoffAt(legs, s)]), ptsNow = xs.map((s) => [s, payoffAtTime(legs, s, days, iv)]), ptsMid = xs.map((s) => [s, payoffAtTime(legs, s, Math.round(days / 2), iv)]);
  const end = pts.map((p) => p[1]), all = [...pts, ...ptsNow, ...ptsMid].map((p) => p[1]);
  const callSlope = legs.filter((l) => l.type === "call").reduce((s, l) => s + l.side * l.qty, 0);
  return { lo, hi, spot, pts, ptsNow, ptsMid, minP: Math.min(...all), maxP: Math.max(...all), bes: payoffBreakevens(legs, lo, hi), days, now: payoffAtTime(legs, spot, days, iv),
    net: legs.reduce((s, l) => s + l.side * l.qty * l.premium, 0), best: Math.max(...end), worst: Math.min(...end), callSlope };
}

function Builder({ chain, currency }: { chain: Json; currency: string }) {
  const strikes = strikesOf(chain);
  const atm = Math.max(0, strikes.findIndex((s) => s >= chain.current_price));
  const [legs, setLegs] = useState<Leg[]>([]);
  const [side, setSide] = useState("1");
  const [type, setType] = useState("call");
  const [strike, setStrike] = useState(String(strikes[atm]));
  const [qty, setQty] = useState("1");
  const make = (s: 1 | -1, t: "call" | "put", k: number, n = 1): Leg | null => {
    const row = (t === "call" ? chain.calls : chain.puts)?.find((r: Json) => r.strike === k);
    const premium = row && (row.bid > 0 && row.ask > 0 ? (row.bid + row.ask) / 2 : row.last_price);
    return premium ? { side: s, type: t, strike: k, qty: n, premium: Math.round(premium * 100) / 100 } : null;
  };
  const at = (off: number) => strikes[Math.min(strikes.length - 1, Math.max(0, atm + off))];
  const preset = (...want: [1 | -1, "call" | "put", number][]) => () => {
    const made = want.map(([s, t, off]) => make(s, t, at(off)));
    if (made.some((l) => !l)) return void toast.error("One of those contracts has no price in this chain.");
    setLegs(made as Leg[]);
  };
  const p = useMemo(() => (legs.length ? payoff(legs, chain) : null), [legs, chain]);
  return (
    <Section title="Strategy builder" description="Profit or loss at expiry from the prices above. Ignores fees, dividends and early exercise. Educational, not advice.">
      <Toolbar>
        <Segmented label="Side" options={[["1", "Buy"], ["-1", "Sell"]]} value={side} onValue={setSide} /><Segmented label="Type" options={[["call", "Call"], ["put", "Put"]]} value={type} onValue={setType} />
        <Select aria-label="Strike" className="w-28" options={strikes} value={strike} onValue={setStrike} />
        <Input type="number" min={1} max={100} aria-label="Quantity" className="w-20" value={qty} onChange={(e) => setQty(e.target.value)} />
        <Button onClick={() => { const leg = make(Number(side) as 1 | -1, type as "call" | "put", Number(strike), Math.max(1, parseInt(qty, 10) || 1)); if (leg) setLegs([...legs, leg]); else toast.error("No price for that contract."); }}>Add leg</Button>
      </Toolbar>
      <Toolbar>
        <span className="text-muted-foreground">Presets</span>
        <Button size="sm" variant="outline" onClick={preset([1, "call", 0])}>Long call</Button><Button size="sm" variant="outline" onClick={preset([1, "call", 0], [-1, "call", 2])}>Bull call spread</Button>
        <Button size="sm" variant="outline" onClick={preset([1, "call", 0], [1, "put", 0])}>Straddle</Button><Button size="sm" variant="outline" onClick={preset([1, "put", -3], [-1, "put", -1], [-1, "call", 1], [1, "call", 3])}>Iron condor</Button>
        {legs.length > 0 && <Button size="sm" variant="ghost" onClick={() => setLegs([])}>Clear</Button>}
      </Toolbar>
      {p ? <>
        <ul className="flex flex-wrap gap-2">{legs.map((l, i) => <li key={i} className="inline-flex items-center gap-2 rounded-md border py-1 pr-1 pl-3 tabular-nums">{l.side > 0 ? "Buy" : "Sell"} {l.qty} {l.type} {l.strike} at {l.premium}<Button size="icon" variant="ghost" className="size-6" aria-label="Remove leg" onClick={() => setLegs(legs.filter((_, j) => j !== i))}><X /></Button></li>)}</ul>
        <Stats items={[[p.net >= 0 ? "You pay" : "You receive", money(Math.abs(p.net), currency)], ["Max profit", p.callSlope > 0 ? "Unlimited" : money(p.best, currency)], ["Max loss", p.callSlope < 0 ? "Unlimited" : money(p.worst, currency)], ["Breakeven", p.bes.length ? p.bes.map((b) => money(b, currency)).join(", ") : "—"], ["Value now at this price", money(p.now, currency), `${p.days} days left`]]} />
        <Canvas label="Strategy payoff" deps={[p]} draw={(c) => drawPayoff(c, p)} />
      </> : <Muted>Pick a preset or add a leg to see its payoff.</Muted>}
    </Section>
  );
}

function Analytics({ path, expiry }: { path: string; expiry: string }) {
  const [kind, setKind] = useState("call");
  const q = useApi(`${path}/options/analytics?${qs({ kind, expiry })}`, { keep: true });
  return (
    <Section title="Greeks" actions={<Segmented label="Type" options={[["call", "Calls"], ["put", "Puts"]]} value={kind} onValue={setKind} />}>
      <Async q={q} quiet>{(d) => <>
        <Stats items={[["ATM IV", pct(d.atm_iv_pct)], ["Skew per 10%", d.skew_10pct], ["IV rank", d.iv_rank], ["IV percentile", d.iv_percentile, plural(d.iv_history_count ?? 0, "reading")], ["Liquid strikes", `${d.liquid_strikes} of ${d.rows?.length ?? 0}`]]} />
        <DataTable rows={d.rows ?? []} rowKey={(r) => r.strike} columns={(["strike", "mid_price", "iv_pct", "delta", "gamma", "theta", "vega"] as const).map((k, i): Column => ({ head: ["Strike", "Mid price", "IV %", "Delta", "Gamma", "Theta", "Vega"][i], cell: (r) => i === 0 ? <strong>{r.strike}</strong> : r[k] ?? "—" }))} />
      </>}</Async>
    </Section>
  );
}

function OiHistory({ symbol, expiry }: { symbol: string; expiry: string }) {
  const { data: d } = useApi(`/api/options/oi-history?${qs({ symbol, days: 90, expiry })}`);
  const snaps: Json[] = d?.snapshots ?? [];
  if (!snaps.length) return null;
  // by_strike is keyed by strike, sometimes serialized as "150.0".
  const at = (s: Json, k: number) => s.by_strike?.[String(k)] ?? s.by_strike?.[k.toFixed(1)] ?? {};
  return (
    <Section title="Open-interest history" description={`Latest put/call ratio ${snaps.at(-1)!.pcr ?? "—"}, max pain ${snaps.at(-1)!.max_pain ?? "—"}.`}>
      <DataTable rows={d.strikes ?? []} rowKey={(k) => k} columns={[{ head: "Strike", cell: (k) => <strong>{k}</strong> }, ...snaps.slice(-6).map((s): Column => ({ head: String(s.fetched_at ?? "").slice(0, 16).replace("T", " "), cell: (k) => `C ${number(at(s, k).call ?? 0)} / P ${number(at(s, k).put ?? 0)}` }))]} />
    </Section>
  );
}

export function OptionsTab({ symbol, currency, earningsIn }: { symbol: string; currency: string; earningsIn?: number }) {
  const path = `/api/stocks/${encodeURIComponent(symbol)}`;
  const [picked, setPicked] = useState("");
  const q = useApi(`${path}/options/chain${picked ? `?expiry=${encodeURIComponent(picked)}` : ""}`, { keep: true });
  const history = useApi(`${path}/options/iv-history`);
  const surface = useApi(`${path}/options/iv-surface?expiries=3`);
  const chain = q.data?.chain;
  const expiry: string = chain?.expiry ?? "";
  const refreshAll = () => refresh(`${path}/options`, "/api/options");
  const usable = (surface.data?.surface ?? []).filter((s: Json) => (s.points ?? []).length > 1);
  return <>
    <Section title="Option chain" actions={<>
      {chain?.expiries?.length > 0 && <Select aria-label="Expiry" className="w-36" options={chain.expiries} value={expiry} onValue={setPicked} />}
      <Action run={async () => { await api.post(`${path}/options/chain/refresh${expiry ? `?expiry=${encodeURIComponent(expiry)}` : ""}`); await refreshAll(); return "Chain refreshed."; }}>Refresh chain</Action>
      <Action run={async () => { await api.post(`${path}/options/refresh`); await refreshAll(); await refresh(`${path}/prediction`); return "IV summary refreshed."; }}>Refresh IV</Action>
    </>}>
      <Async q={q} rows={8} quiet>{(d) => {
        if (!chain) return <Muted>{d.error ?? "No option chain for this symbol."}</Muted>;
        const strikes = strikesOf(chain), atm = strikes.findIndex((s) => s >= chain.current_price), near = strikes.slice(Math.max(0, atm - 8), atm + 8);
        const calls = new Map(chain.calls?.map((c: Json) => [c.strike, c])), puts = new Map(chain.puts?.map((p: Json) => [p.strike, p]));
        const rows = near.map((strike) => ({ strike, call: calls.get(strike) as Json, put: puts.get(strike) as Json }));
        const side = (k: "call" | "put", name: string): Column[] => [{ head: `${name} OI`, cell: (r) => number(r[k]?.open_interest) }, { head: `${name} bid/ask`, cell: (r) => r[k] ? `${r[k].bid}/${r[k].ask}` : "—" }, { head: `${name} delta`, cell: (r) => r[k]?.delta ?? "—" }];
        const days = Math.round((+new Date(expiry) - Date.now()) / 864e5), callOi = oi(chain.calls), putOi = oi(chain.puts);
        return <>
          <Stats items={[["Spot", money(chain.current_price, currency)], ["Max pain", chain.max_pain_strike], ["Open interest", `${callOi.toLocaleString()} calls, ${putOi.toLocaleString()} puts`, callOi > 0 && `put/call ratio ${(putOi / callOi).toFixed(2)}`], ["Data", d.provenance?.freshness_state ?? "unknown", d.provenance?.source]]} />
          {earningsIn != null && earningsIn >= 0 && days >= earningsIn && <Muted>Earnings fall before this expiry.</Muted>}
          <DataTable rows={rows} rowKey={(r) => r.strike} columns={[...side("put", "Put"), { head: "Strike", cell: (r) => <strong>{r.strike}</strong> }, ...side("call", "Call")]} />
          <Canvas label="Implied volatility by strike" height={160} deps={[chain]} draw={(c) => drawIvSkew(c, chain)} />
        </>;
      }}</Async>
    </Section>
    {chain && strikesOf(chain).length > 0 && <><Builder key={expiry} chain={chain} currency={currency} /><Analytics path={path} expiry={expiry} /><OiHistory symbol={symbol} expiry={expiry} /></>}
    {history.data?.history?.length > 1 && <Section title="Implied against realized volatility"><Canvas label="Implied volatility history" height={180} deps={[history.data]} draw={(c) => drawIvHistory(c, history.data.history)} /></Section>}
    {usable.length > 0 && <Section title="Implied volatility across expiries" description="Solid lines are calls, dashed are puts."><Canvas label="Implied volatility surface" height={220} deps={[surface.data]} draw={(c) => drawIvSurface(c, usable)} /></Section>}
  </>;
}
