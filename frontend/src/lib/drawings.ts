/** Chart drawings are stored per symbol on this device and anchored to dates. */
import type { Bar, ResolvedDrawing } from "./charts/engine";

export interface Drawing { type: string; d1: string; v1: number; d2?: string; v2?: number; label?: string }
export const DRAW_TOOLS: [string, string][] = [["trend", "Trend line"], ["hline", "Horizontal"], ["fib", "Fibonacci"], ["rect", "Box"], ["measure", "Measure"], ["text", "Text"]];

const key = (symbol: string) => `drawings:${symbol}`;

export function loadDrawings(symbol: string): Drawing[] {
  try { return JSON.parse(localStorage.getItem(key(symbol)) || "[]"); } catch { return []; }
}
export function saveDrawings(symbol: string, drawings: Drawing[]) {
  try { localStorage.setItem(key(symbol), JSON.stringify(drawings)); } catch { /* storage unavailable */ }
}

export function resolveDrawings(drawings: Drawing[], series: Bar[]): ResolvedDrawing[] {
  const index = new Map(series.map((p, i) => [p.date, i]));
  return drawings.filter((d) => index.has(d.d1)).map((d) => ({
    type: d.type, i1: index.get(d.d1)!, v1: d.v1,
    i2: d.d2 && index.has(d.d2) ? index.get(d.d2)! : series.length - 1,
    v2: d.v2, label: d.label,
  }));
}
