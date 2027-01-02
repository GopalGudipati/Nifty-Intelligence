import { useEffect, useMemo, useRef } from "react";
import {
  AreaSeries,
  BarSeries,
  BaselineSeries,
  CandlestickSeries,
  ColorType,
  HistogramSeries,
  LineSeries,
  createChart,
  type IChartApi,
  type ISeriesApi,
  type UTCTimestamp,
} from "lightweight-charts";
import type { Bar, Line } from "@/lib/charts/engine";

export type ChartSeriesType = "candles" | "line" | "area" | "bar" | "baseline";

interface Props {
  symbol: string;
  series: Bar[];
  type: ChartSeriesType | string;
  lines?: Line[];
  height?: number;
  onHover?: (bar: Bar | null) => void;
}

function toTime(dateStr: string): UTCTimestamp | null {
  if (typeof dateStr !== "string") return null;
  const day = /^\d{4}-\d{2}-\d{2}$/.test(dateStr);
  // Never interpret unzoned intraday timestamps in the browser's local timezone.
  if (!day && !/^\d{4}-\d{2}-\d{2}T.*(?:Z|[+-]\d{2}:\d{2})$/.test(dateStr)) return null;
  const calendarDay = Date.parse(dateStr.slice(0, 10) + "T00:00:00Z");
  if (!Number.isFinite(calendarDay) || new Date(calendarDay).toISOString().slice(0, 10) !== dateStr.slice(0, 10)) return null;
  const ms = Date.parse(dateStr);
  return Number.isFinite(ms) ? Math.floor(ms / 1000) as UTCTimestamp : null;
}

const positive = (value: unknown): value is number =>
  typeof value === "number" && Number.isFinite(value) && value > 0;

function normalizedBars(series: Bar[], isOhlc: boolean) {
  const valid = new Map<number, { bar: Bar; index: number; time: UTCTimestamp }>();
  const duplicates = new Set<number>();
  series.forEach((bar, index) => {
    const time = toTime(bar.date);
    if (time === null || !positive(bar.close)) return;
    if (isOhlc && (!positive(bar.open) || !positive(bar.high) || !positive(bar.low)
        || bar.high < Math.max(bar.open, bar.close) || bar.low > Math.min(bar.open, bar.close))) return;
    if (valid.has(time)) duplicates.add(time);
    valid.set(time, { bar, index, time });
  });
  return [...valid.values()].filter((row) => !duplicates.has(row.time)).sort((a, b) => a.time - b.time);
}

/** Typed React adapter for TradingView Lightweight Charts (Apache-2.0). */
export function LightweightPriceChart({ symbol, series, type, lines = [], height = 380, onHover }: Props) {
  const containerRef = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const mainSeriesRef = useRef<ISeriesApi<any> | null>(null);
  const volumeSeriesRef = useRef<ISeriesApi<"Histogram"> | null>(null);
  const barMapRef = useRef<Map<string, Bar>>(new Map());
  const overlayRefs = useRef<ISeriesApi<"Line">[]>([]);
  const prevKeyRef = useRef<string>("");
  const isOhlc = type === "candles" || type === "bar";
  const data = useMemo(() => normalizedBars(series, isOhlc), [series, isOhlc]);
  const hoverRef = useRef(onHover);
  hoverRef.current = onHover;

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;

    const chart = createChart(el, {
      width: el.clientWidth || 640,
      height,
      layout: {
        background: { type: ColorType.Solid, color: "transparent" },
        textColor: "#94a3b8",
      },
      grid: {
        vertLines: { color: "rgba(148, 163, 184, 0.1)" },
        horzLines: { color: "rgba(148, 163, 184, 0.1)" },
      },
      rightPriceScale: { borderColor: "rgba(148, 163, 184, 0.2)" },
      timeScale: { borderColor: "rgba(148, 163, 184, 0.2)", timeVisible: true },
    });
    chartRef.current = chart;

    const SeriesDef =
      type === "candles"
        ? CandlestickSeries
        : type === "area"
          ? AreaSeries
          : type === "bar"
            ? BarSeries
            : type === "baseline"
              ? BaselineSeries
              : LineSeries;

    const main = chart.addSeries(SeriesDef as any, {
      upColor: "#22c55e",
      downColor: "#ef4444",
      wickUpColor: "#22c55e",
      wickDownColor: "#ef4444",
      borderVisible: false,
      color: "#38bdf8",
    });
    mainSeriesRef.current = main;

    const vol = chart.addSeries(HistogramSeries, {
      priceFormat: { type: "volume" },
      priceScaleId: "",
    });
    vol.priceScale().applyOptions({ scaleMargins: { top: 0.8, bottom: 0 } });
    volumeSeriesRef.current = vol;

    overlayRefs.current = lines.map((line) => chart.addSeries(LineSeries, {
      color: line.color || "#388bfd",
      lineWidth: 1,
      priceLineVisible: false,
      title: line.label,
    }));

    chart.subscribeCrosshairMove((param) => {
      if (param.time === undefined) {
        hoverRef.current?.(null);
        return;
      }
      const key = typeof param.time === "string" ? param.time : String(param.time);
      hoverRef.current?.(barMapRef.current.get(key) ?? null);
    });

    const ro = new ResizeObserver((entries) => {
      const width = entries[0]?.contentRect.width;
      if (width && width > 0) chart.applyOptions({ width });
    });
    ro.observe(el);

    return () => {
      ro.disconnect();
      chart.remove();
      chartRef.current = null;
      mainSeriesRef.current = null;
      volumeSeriesRef.current = null;
      overlayRefs.current = [];
      barMapRef.current.clear();
      prevKeyRef.current = "";
    };
  }, [symbol, type, height, lines.length]);

  useEffect(() => {
    const main = mainSeriesRef.current;
    const vol = volumeSeriesRef.current;
    if (!main || !vol) return;
    barMapRef.current = new Map(data.map(({ time, bar }) => [String(time), bar]));
    main.setData(data.map(({ time, bar }) => isOhlc
      ? { time, open: bar.open!, high: bar.high!, low: bar.low!, close: bar.close }
      : { time, value: bar.close }));
    vol.setData(data.flatMap(({ time, bar }) =>
      typeof bar.volume === "number" && Number.isFinite(bar.volume) && bar.volume >= 0
        ? [{ time, value: bar.volume, color: positive(bar.open) && bar.close >= bar.open
          ? "rgba(34,197,94,0.3)" : "rgba(148,163,184,0.3)" }]
        : []));
    lines.forEach((line, lineIndex) => {
      const overlay = overlayRefs.current[lineIndex];
      if (!overlay) return;
      overlay.applyOptions({ color: line.color || "#388bfd", title: line.label });
      overlay.setData(data.map(({ time, index }) => {
        const value = line.values[index];
        return typeof value === "number" && Number.isFinite(value) ? { time, value } : { time };
      }));
    });
    // Full replacement also handles historical corrections and truncation. Do
    // not reset zoom when an update preserves the visible history start.
    const seriesKey = data.length ? `${symbol}|${type}|${data[0].time}` : "";
    if (seriesKey && seriesKey !== prevKeyRef.current) chartRef.current?.timeScale().fitContent();
    prevKeyRef.current = seriesKey;
    hoverRef.current?.(null);
  }, [symbol, type, height, data, isOhlc, lines]);

  return (
    <div
      role="img"
      aria-label={`${symbol} interactive financial chart`}
      className="w-full rounded-md"
    >
      <div ref={containerRef} aria-hidden="true" className="w-full" style={{ height }} />
      {series.length !== data.length && <p className="text-xs text-muted-foreground">Skipped {series.length - data.length} invalid or duplicate bars.</p>}
    </div>
  );
}
