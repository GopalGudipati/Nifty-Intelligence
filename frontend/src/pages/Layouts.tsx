import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { toast } from "sonner";
import { PriceChart } from "@/components/charts/PriceChart";
import { Action, Async, Check, Page, Section, Segmented, Select, Toolbar } from "@/components/shared";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { api, refresh, useApi, type Json } from "@/lib/api";
import type { Bar } from "@/lib/charts/engine";
import { smaValues } from "@/lib/charts/indicators";
import { DRAW_TOOLS, loadDrawings, saveDrawings, type Drawing } from "@/lib/drawings";
import { number, plural } from "@/lib/format";

const DEFAULTS = ["AAPL", "RELIANCE", "BTCUSD", "NIFTY"];
const NONE: Bar[] = [];

interface PanelProps { symbol: string; range: string; type: string; sma: boolean; replay: number | null; tool: string | null; magnet: boolean; focus: { date: string; from: number } | null; index: number; version: number; onFocus: (date: string | null) => void; onSymbol: (s: string) => void; onDrawn: (symbol: string) => void }

function Panel({ symbol, range, type, sma, replay, tool, magnet, focus, index, version, onFocus, onSymbol, onDrawn }: PanelProps) {
  const [text, setText] = useState(symbol);
  useEffect(() => setText(symbol), [symbol]);
  const q = useApi(symbol ? `/api/stocks/${encodeURIComponent(symbol)}/history?range=${range}&format=ohlc&agg=day` : null, { keep: true });
  const all: Bar[] = q.data?.series ?? NONE;
  const series = useMemo(() => (replay === null ? all : all.slice(0, Math.max(2, Math.ceil((all.length * replay) / 1000)))), [all, replay]);
  const lines = useMemo(() => (sma ? [{ values: smaValues(series.map((p) => p.close), 50), color: "#388bfd", label: "SMA50" }] : []), [series, sma]);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const drawings = useMemo(() => loadDrawings(symbol), [symbol, version]);
  const bar = focus && series.find((p) => p.date === focus.date);
  return (
    <Card className="py-4">
      <CardContent className="flex flex-col gap-3 px-4">
        <form className="flex items-center gap-2" onSubmit={(e) => { e.preventDefault(); onSymbol(text.trim().toUpperCase()); }}>
          <Input aria-label={`Symbol for chart ${index + 1}`} list="all-symbols" className="w-32" value={text} onChange={(e) => setText(e.target.value)} />
          <Button type="submit" variant="outline">Load</Button>
          {symbol && <Button asChild variant="link" className="ml-auto px-0"><Link to={`/stock/${encodeURIComponent(symbol)}`}>Open {symbol}</Link></Button>}
        </form>
        {symbol ? <Async q={q} rows={6}>{() => <>
          <PriceChart symbol={symbol} series={series} type={type} lines={lines} height={260} tool={tool} magnet={magnet} drawings={drawings}
            onDraw={(next: Drawing[]) => { saveDrawings(symbol, next); onDrawn(symbol); }}
            focusDate={focus && focus.from !== index ? focus.date : null} onHover={(b) => onFocus(b?.date ?? null)} />
          <p className="min-h-5 text-xs text-muted-foreground tabular-nums">
            {bar ? `${bar.date}: O ${number(bar.open)} H ${number(bar.high)} L ${number(bar.low)} C ${number(bar.close)}` : `${plural(series.length, "bar")}${replay !== null && series.length ? `, replayed to ${series.at(-1)!.date}` : ""}`}
          </p>
        </>}</Async> : <p className="text-muted-foreground">Enter a symbol to show a chart.</p>}
      </CardContent>
    </Card>
  );
}

export default function Layouts() {
  const [params, setParams] = useSearchParams();
  const given = [1, 2, 3, 4].map((i) => (params.get(`s${i}`) ?? "").toUpperCase());
  const symbols = given.some(Boolean) ? given : DEFAULTS;
  const range = ["1D", "1W", "1M", "6M", "1Y", "5Y"].includes(params.get("range") ?? "") ? params.get("range")! : "1M";
  const type = params.get("type") === "candles" ? "candles" : "line";
  const [sma, setSma] = useState(true);
  const [replayOn, setReplayOn] = useState(false);
  const [replay, setReplay] = useState(1000);
  const [tool, setTool] = useState<string | null>(null);
  const [magnet, setMagnet] = useState(false);
  const [focus, setFocus] = useState<{ date: string; from: number } | null>(null);
  const [version, setVersion] = useState(0);
  const [lastDrawn, setLastDrawn] = useState("");
  const [name, setName] = useState("");
  const [saved, setSaved] = useState("");
  const layouts = useApi("/api/layouts");
  const asParams = () => ({ ...Object.fromEntries(symbols.map((s, i) => [`s${i + 1}`, s]).filter(([, s]) => s)), range, type });
  const update = (patch: Record<string, string>) => setParams({ ...asParams(), ...patch }, { replace: true });

  return (
    <Page title="Chart layouts" description="Four charts side by side. Range, type and replay apply to all, and pointing at one chart shows the same date on the others.">
      <Section title="Controls" actions={
        <Action run={async () => { const url = `${location.origin}/layouts?${new URLSearchParams(asParams())}`; await navigator.clipboard.writeText(url); return "Link copied."; }}>Copy link</Action>
      }>
        <Toolbar>
          <Segmented label="Range" options={["1D", "1W", "1M", "6M", "1Y", "5Y"]} value={range} onValue={(v) => update({ range: v })} />
          <Segmented label="Chart type" options={[["line", "Line"], ["candles", "Candles"]]} value={type} onValue={(v) => update({ type: v })} />
          <Check label="SMA 50" checked={sma} onChange={setSma} />
          <Check label="Replay" checked={replayOn} onChange={setReplayOn} />
          {replayOn && <input type="range" min={25} max={1000} value={replay} aria-label="Replay position" className="w-40 accent-primary" onChange={(e) => setReplay(Number(e.target.value))} />}
        </Toolbar>
        <Toolbar>
          <Segmented label="Draw" options={DRAW_TOOLS} value={tool ?? ""} onValue={(v) => setTool(tool === v ? null : v)} />
          <Check label="Snap to prices" checked={magnet} onChange={setMagnet} />
          <Button variant="outline" disabled={!lastDrawn} onClick={() => { saveDrawings(lastDrawn, loadDrawings(lastDrawn).slice(0, -1)); setLastDrawn(""); setVersion(version + 1); }}>Undo last drawing</Button>
        </Toolbar>
        <Toolbar>
          {!!layouts.data?.length && <>
            <Select aria-label="Saved layouts" className="w-48" value={saved} options={[["", "Saved layouts"], ...layouts.data.map((l: Json) => [l.id, l.name])]} onValue={(id) => { setSaved(id); const row = layouts.data.find((l: Json) => String(l.id) === id); if (row) setParams(row.params); }} />
            <Action disabled={!saved} run={async () => { await api.del(`/api/layouts/${saved}`); setSaved(""); await refresh("/api/layouts"); return "Layout deleted."; }}>Delete layout</Action>
          </>}
          <Input aria-label="Layout name" placeholder="Layout name" className="w-44" value={name} onChange={(e) => setName(e.target.value)} />
          <Action disabled={!name.trim()} run={async () => { await api.post("/api/layouts", { name: name.trim(), params: asParams() }); setName(""); await refresh("/api/layouts"); toast.success(`Saved “${name}”.`); }}>Save layout</Action>
        </Toolbar>
      </Section>
      <div className="grid gap-4 lg:grid-cols-2">
        {symbols.map((symbol, i) => (
          <Panel key={i} index={i} symbol={symbol} range={range} type={type} sma={sma} replay={replayOn ? replay : null} tool={tool} magnet={magnet} focus={focus} version={version}
            onFocus={(date) => setFocus(date ? { date, from: i } : null)} onSymbol={(s) => update({ [`s${i + 1}`]: s })} onDrawn={(s) => { setLastDrawn(s); setVersion((v) => v + 1); }} />
        ))}
      </div>
    </Page>
  );
}
