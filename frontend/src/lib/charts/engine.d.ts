export interface Bar { date: string; close: number; open?: number; high?: number; low?: number; volume?: number }
export interface Line { values: (number | null)[]; color: string; label: string }
export interface Marker { index: number; color?: string; label?: string; tick?: boolean }
export interface ResolvedDrawing { type: string; i1: number; v1: number; i2?: number; v2?: number; label?: string }
export interface Leg { side: 1 | -1; type: "call" | "put"; strike: number; qty: number; premium: number }
type Hover = ((bar: Bar | null) => void) | null;
export function drawChart(canvas: HTMLCanvasElement, series: Bar[], onHover: Hover, forecast: number[] | null, sma: Line[], fan: any[] | null, markers: Marker[], log: boolean, drawings: ResolvedDrawing[], focus?: number | null): void;
export function drawCandles(canvas: HTMLCanvasElement, series: Bar[], onHover: Hover, sma: Line[], markers: Marker[], log: boolean, drawings: ResolvedDrawing[], focus?: number | null): void;
export function evalFormula(expr: string, series: Bar[]): (number | null)[];
export function payoffAt(legs: Leg[], spot: number): number;
export function payoffAtTime(legs: Leg[], spot: number, days: number, ivPct: number): number;
export function payoffBreakevens(legs: Leg[], lo: number, hi: number): number[];
export function attachTouchGestures(canvas: HTMLCanvasElement): void;
