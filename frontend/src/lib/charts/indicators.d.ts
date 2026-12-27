import type { Bar } from "./engine";
type Values = (number | null)[];
export function smaValues(closes: number[], period: number): Values;
export function emaSeries(values: Values, period: number): Values;
export function bbValues(closes: number[], period?: number, mult?: number): { mid: Values; upper: Values; lower: Values };
export function vwapValues(series: Bar[]): Values;
export function stochSeries(series: Bar[], k?: number, d?: number): { k: Values; d: Values };
export function atrSeries(series: Bar[], period?: number): Values;
export function rsiSeries(closes: number[], period?: number): Values;
