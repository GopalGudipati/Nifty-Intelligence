import { useRef, type RefObject } from "react";
import { Canvas, type ChartCanvas } from "@/components/shared/canvas";
import { drawCandles, drawChart, type Bar, type Line, type Marker, type ResolvedDrawing } from "@/lib/charts/engine";
import { resolveDrawings, type Drawing } from "@/lib/drawings";

interface Props {
  symbol: string;
  series: Bar[];
  type: string;
  lines?: Line[];
  forecast?: number[] | null;
  fan?: unknown[] | null;
  markers?: Marker[];
  log?: boolean;
  height?: number;
  tool?: string | null;
  magnet?: boolean;
  drawings?: Drawing[];
  onDraw?: (next: Drawing[]) => void;
  focusDate?: string | null;
  onHover?: (bar: Bar | null) => void;
  canvasRef?: RefObject<ChartCanvas | null>;
}

type Point = { i: number; date: string; v: number };
const NONE: never[] = [];

/** Line or candlestick chart with volume, overlays, forecast and drawing tools. */
export function PriceChart({ symbol, series, type, lines = NONE, forecast = null, fan = null, markers = NONE, log = false, height = 380, tool, magnet, drawings = NONE, onDraw, focusDate, onHover, canvasRef }: Props) {
  const own = useRef<ChartCanvas>(null);
  const ref = canvasRef ?? own;
  const pending = useRef<Point | null>(null);
  const hover = useRef(onHover);
  hover.current = onHover;

  const draw = (canvas: ChartCanvas & { _key?: string }, preview?: ResolvedDrawing) => {
    // Zoom and pan only carry over while the same bars are on screen.
    const key = `${symbol}|${type}|${series[0]?.date}|${series.length}|${forecast?.length ?? 0}`;
    if (canvas._key !== key) { canvas._view = undefined; canvas._key = key; }
    const shapes = resolveDrawings(drawings, series);
    if (preview) shapes.push(preview);
    canvas._drawings = shapes;
    const at = focusDate ? series.findIndex((p) => p.date === focusDate) : -1;
    const focus = at >= 0 ? at : null;
    const onBar = (bar: Bar | null) => hover.current?.(bar);
    if (type === "candles") drawCandles(canvas, series, onBar, lines, markers, log, shapes, focus);
    else drawChart(canvas, series, onBar, forecast, lines, fan, markers, log, shapes, focus);
  };

  const toPoint = (e: React.PointerEvent): Point | null => {
    const canvas = ref.current;
    if (!canvas?._chartScale || !series.length) return null;
    const box = canvas.getBoundingClientRect();
    const i = Math.max(0, Math.min(series.length - 1, Math.round(canvas._chartScale.invertX(e.clientX - box.left))));
    let v = canvas._chartScale.invertY(e.clientY - box.top);
    if (magnet) {
      const bar = series[i];
      v = [bar.open, bar.high, bar.low, bar.close].map((c) => c ?? bar.close).reduce((best, c) => (Math.abs(c - v) < Math.abs(best - v) ? c : best));
    }
    return { i, date: series[i].date, v };
  };

  const onPointerDown = (e: React.PointerEvent) => {
    if (!tool || !onDraw) return;
    const pt = toPoint(e);
    if (!pt) return;
    const start = pending.current;
    if (tool === "hline") onDraw([...drawings, { type: tool, d1: pt.date, v1: pt.v }]);
    else if (tool === "text") {
      const label = window.prompt("Label text:");
      if (label) onDraw([...drawings, { type: tool, d1: pt.date, v1: pt.v, label }]);
    } else if (!start) {
      pending.current = pt;
      draw(ref.current!, { type: "pending", i1: pt.i, v1: pt.v });
    } else {
      pending.current = null;
      onDraw([...drawings, { type: tool, d1: start.date, v1: start.v, d2: pt.date, v2: pt.v }]);
    }
  };
  const onPointerMove = (e: React.PointerEvent) => {
    const start = pending.current;
    if (!start || !tool) return;
    const pt = toPoint(e);
    if (pt) draw(ref.current!, { type: tool, i1: start.i, v1: start.v, i2: pt.i, v2: pt.v });
  };

  return (
    <Canvas
      canvasRef={ref} gestures height={height} label={`${symbol} price chart`} className={tool ? "cursor-crosshair" : undefined}
      onPointerDown={onPointerDown} onPointerMove={onPointerMove}
      deps={[symbol, series, type, lines, forecast, fan, markers, log, drawings, focusDate, tool]}
      draw={(canvas) => { pending.current = null; draw(canvas); }}
    />
  );
}
