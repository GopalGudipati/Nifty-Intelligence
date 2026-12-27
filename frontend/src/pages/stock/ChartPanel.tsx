import { ChevronLeft, ChevronRight } from "lucide-react";
import { useMemo, useRef, useState } from "react";
import { toast } from "sonner";
import { PriceChart } from "@/components/charts/PriceChart";
import { Action, Async, Check, Section, Segmented, Select, Toolbar } from "@/components/shared";
import { Canvas, type ChartCanvas } from "@/components/shared/canvas";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api, refresh, useApi, type Json } from "@/lib/api";
import { evalFormula, type Bar, type Line, type Marker } from "@/lib/charts/engine";
import { atrSeries, bbValues, emaSeries, rsiSeries, smaValues, stochSeries, vwapValues } from "@/lib/charts/indicators";
import { drawIndicator } from "@/lib/charts/panels";
import { DRAW_TOOLS, loadDrawings, saveDrawings, type Drawing } from "@/lib/drawings";
import { money } from "@/lib/format";

const OVERLAYS = { sma50: "SMA 50", sma200: "SMA 200", ema: "EMA 20", bb: "Bollinger", vwap: "VWAP" };
const LOWER = { rsi: "RSI", macd: "MACD", stoch: "Stochastic", atr: "ATR" };
type Toggles = Partial<Record<keyof typeof OVERLAYS | keyof typeof LOWER | "fan" | "log", boolean>>;
const NONE: Bar[] = [];

function lowerPanels(series: Bar[], on: Toggles) {
  const closes = series.map((p) => p.close);
  const bounds = (vals: (number | null)[]) => { const v = vals.filter((x): x is number => x != null); return [Math.min(0, ...v), Math.max(0, ...v)]; };
  const out: { key: string; label: string; lines: Json[]; range: number[] }[] = [];
  if (on.rsi) out.push({ key: "rsi", label: "RSI", lines: [{ data: rsiSeries(closes), color: "#d29922", label: "RSI14" }], range: [0, 100] });
  if (on.macd) {
    const fast = emaSeries(closes, 12), slow = emaSeries(closes, 26);
    const macd = closes.map((_, i) => (fast[i] != null && slow[i] != null ? fast[i]! - slow[i]! : null));
    const signal = emaSeries(macd, 9);
    const hist = macd.map((v, i) => (v != null && signal[i] != null ? v - signal[i]! : null));
    out.push({ key: "macd", label: "MACD", lines: [{ data: hist, color: "#8b98a5", label: "Hist", bars: true }, { data: macd, color: "#388bfd", label: "MACD" }, { data: signal, color: "#d29922", label: "Signal", dashed: true }], range: bounds([...macd, ...signal, ...hist]) });
  }
  if (on.stoch) { const s = stochSeries(series); out.push({ key: "stoch", label: "Stochastic", lines: [{ data: s.k, color: "#388bfd", label: "%K" }, { data: s.d, color: "#d29922", label: "%D", dashed: true }], range: [0, 100] }); }
  if (on.atr) { const a = atrSeries(series); out.push({ key: "atr", label: "ATR", lines: [{ data: a, color: "#bc8cff", label: "ATR14" }], range: bounds(a) }); }
  return out;
}

export function ChartPanel({ symbol, quote, prediction }: { symbol: string; quote: Json; prediction?: Json }) {
  const [range, setRange] = useState("1M");
  const [agg, setAgg] = useState("day");
  const [type, setType] = useState("line");
  const [on, setOn] = useState<Toggles>({ sma50: true, fan: true });
  const [replay, setReplay] = useState<number | null>(null);
  const [bar, setBar] = useState<Bar | null>(null);
  const [tool, setTool] = useState<string | null>(null);
  const [magnet, setMagnet] = useState(false);
  const [drawings, setDrawings] = useState<Drawing[]>(() => loadDrawings(symbol));
  const [formula, setFormula] = useState("");
  const [custom, setCustom] = useState("");
  const canvas = useRef<ChartCanvas>(null);
  const path = `/api/stocks/${encodeURIComponent(symbol)}`;
  const q = useApi(`${path}/history?range=${range}&format=ohlc&agg=${range === "1D" ? "day" : agg}`, { keep: true });
  const events = useApi(`${path}/earnings-events`);
  const surprises = useApi(`${path}/earnings-surprises`);
  const all: Bar[] = q.data?.series ?? NONE;
  const last = all.length - 1;
  const position = replay === null ? last : Math.min(replay, last);
  const replaying = replay !== null && position < last;
  const series = useMemo(() => (replaying ? all.slice(0, position + 1) : all), [all, replaying, position]);
  const toggle = (k: keyof Toggles) => (v: boolean) => setOn({ ...on, [k]: v });
  const draw = (next: Drawing[]) => { setDrawings(next); saveDrawings(symbol, next); };

  const lines = useMemo(() => {
    const closes = series.map((p) => p.close), out: Line[] = [];
    if (on.sma50) out.push({ values: smaValues(closes, 50), color: "#388bfd", label: "SMA50" });
    if (on.sma200) out.push({ values: smaValues(closes, 200), color: "#d29922", label: "SMA200" });
    if (on.ema) out.push({ values: emaSeries(closes, 20), color: "#bc8cff", label: "EMA20" });
    if (on.bb) { const b = bbValues(closes); out.push({ values: b.upper, color: "#8b98a5", label: "Bollinger upper" }, { values: b.lower, color: "#8b98a5", label: "Bollinger lower" }); }
    if (on.vwap) out.push({ values: vwapValues(series), color: "#f778ba", label: "VWAP" });
    if (custom) try { out.push({ values: evalFormula(custom, series), color: "#f778ba", label: custom.slice(0, 22) }); } catch { /* reported when plotted */ }
    return out;
  }, [series, on, custom]);

  const ahead = range !== "1D" && !replaying && type === "line";
  const forecast = useMemo<number[] | null>(() => (ahead ? prediction?.forecast_path?.slice(0, 30) ?? null : null), [ahead, prediction]);
  const fan = useMemo(() => (ahead && on.fan ? prediction?.monte_carlo_fan?.slice(0, 30) ?? null : null), [ahead, on.fan, prediction]);
  const markers = useMemo(() => {
    const index = new Map(series.map((p, i) => [p.date, i])), out: Marker[] = [];
    const surprise = new Map((surprises.data?.surprises ?? []).map((s: Json) => [s.date, s.surprise_pct]));
    for (const e of events.data?.events ?? []) {
      const at = index.get(e.trading_date || e.date), s = surprise.get(e.date) as number | undefined;
      if (at != null) out.push({ index: at, tick: true, color: s != null && s >= 0 ? "#2ea043" : "#f85149" });
    }
    if (forecast) for (const [days, label, color] of [[prediction?.earnings?.days_to, "earnings", "#f85149"], [prediction?.dividend?.days_to_ex, "ex-div", "#58a6ff"]] as const)
      if (days != null && days >= 0) out.push({ index: series.length + Math.min(days, forecast.length), label: `${label} ${days}d`, color });
    return out;
  }, [series, events.data, surprises.data, forecast, prediction]);
  const lower = useMemo(() => lowerPanels(series, on), [series, on]);

  return (
    <Section title="Chart" actions={<>
      <Segmented label="Range" options={["1D", "1W", "1M", "6M", "1Y", "5Y"]} value={range} onValue={(v) => { setRange(v); setReplay(null); }} />
      <Segmented label="Chart type" options={[["line", "Line"], ["candles", "Candles"]]} value={type} onValue={setType} />
      <Select aria-label="Bar size" className="w-28" options={[["day", "Daily"], ["week", "Weekly"], ["month", "Monthly"]]} value={agg} onValue={(v) => { setAgg(v); setReplay(null); }} />
    </>}>
      <Async q={q} rows={8}>{() => series.length ? <>
        <PriceChart symbol={symbol} series={series} type={type} lines={lines} forecast={forecast} fan={fan} markers={markers} log={!!on.log} tool={tool} magnet={magnet} drawings={drawings} onDraw={draw} onHover={setBar} canvasRef={canvas} />
        <p className="min-h-5 text-muted-foreground tabular-nums">{bar ? `${bar.date}: open ${money(bar.open, quote.currency)}, high ${money(bar.high, quote.currency)}, low ${money(bar.low, quote.currency)}, close ${money(bar.close, quote.currency)}` : tool ? (["hline", "text"].includes(tool) ? "Click the chart to place it." : "Click two points on the chart.") : "Ticks along the top mark past earnings: green beat, red missed. The dashed line is the forecast."}</p>
        {lower.map((p) => <Canvas key={p.key} label={`${p.label} indicator`} height={110} deps={[p]} draw={(c) => drawIndicator(c, p.lines, p.range)} />)}
      </> : <p className="text-muted-foreground">No price history for this range.</p>}</Async>
      <Toolbar className="gap-x-4 gap-y-0 border-t pt-3">
        {Object.entries({ ...OVERLAYS, ...LOWER, fan: "Forecast range", log: "Log scale" }).map(([k, label]) => <Check key={k} label={label} checked={!!on[k as keyof Toggles]} onChange={toggle(k as keyof Toggles)} />)}
      </Toolbar>
      <Toolbar>
        <Segmented label="Draw" options={DRAW_TOOLS} value={tool ?? ""} onValue={(v) => setTool(tool === v ? null : v)} />
        <Check label="Snap to prices" checked={magnet} onChange={setMagnet} />
        {drawings.length > 0 && <>
          <Button variant="outline" onClick={() => draw(drawings.slice(0, -1))}>Undo</Button>
          <Button variant="outline" onClick={() => draw([])}>Clear drawings</Button>
          <Action run={async () => {
            const level = drawings.at(-1)!.v1, condition = quote.price < level ? "above" : "below";
            await api.post("/api/alerts", { symbol, condition, target_price: level });
            await refresh("/api/alerts");
            return `Alert created: ${condition} ${money(level, quote.currency)}.`;
          }}>Alert at last line</Action>
        </>}
      </Toolbar>
      <Toolbar>
        <Check label="Replay" checked={replay !== null} onChange={(v) => setReplay(v ? last : null)} />
        {replay !== null && <>
          <Button size="icon" variant="outline" aria-label="Step back" onClick={() => setReplay(Math.max(1, position - 1))}><ChevronLeft /></Button>
          <input type="range" min={1} max={Math.max(1, last)} value={position} aria-label="Replay position" className="w-40 accent-primary" onChange={(e) => setReplay(Number(e.target.value))} />
          <Button size="icon" variant="outline" aria-label="Step forward" onClick={() => setReplay(Math.min(last, position + 1))}><ChevronRight /></Button>
          <span className="text-muted-foreground">{series.at(-1)?.date}</span>
        </>}
        <form className="flex gap-2" onSubmit={(e) => {
          e.preventDefault();
          try { if (formula.trim()) evalFormula(formula, all); setCustom(formula.trim()); } catch (err) { toast.error((err as Error).message); }
        }}>
          <Input aria-label="Custom indicator formula" placeholder="Custom line: sma(close,50)" className="w-56" value={formula} onChange={(e) => setFormula(e.target.value)} />
          <Button type="submit" variant="outline">Plot</Button>
        </form>
        <Button variant="outline" onClick={() => { const a = Object.assign(document.createElement("a"), { href: canvas.current?.toDataURL("image/png"), download: `${symbol}-chart.png` }); a.click(); }}>Save image</Button>
      </Toolbar>
    </Section>
  );
}
