import { useEffect, useRef } from "react";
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
  type Time,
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

function toTime(dateStr: string): Time {
  if (/^\d{4}-\d{2}-\d{2}$/.test(dateStr)) return dateStr as Time;
  const ms = Date.parse(dateStr);
  return (Number.isFinite(ms) ? Math.floor(ms / 1000) : 0) as Time;
}

/** Typed React adapter for TradingView Lightweight Charts (Apache-2.0). */
export function LightweightPriceChart({ symbol, series, type, lines = [], height = 380, onHover }: Props) {
  const containerRef = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const mainSeriesRef = useRef<ISeriesApi<any> | null>(null);
  const volumeSeriesRef = useRef<ISeriesApi<"Histogram"> | null>(null);
  const barMapRef = useRef<Map<string, Bar>>(new Map());
  const prevLenRef = useRef<number>(0);
  const prevKeyRef = useRef<string>("");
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

    for (const line of lines) {
      const overlay = chart.addSeries(LineSeries, {
        color: line.color || "#388bfd",
        lineWidth: 1,
        priceLineVisible: false,
      });
      const overlayData = series
        .map((b, idx) => {
          const val = line.values[idx];
          return typeof val === "number" && Number.isFinite(val)
            ? { time: toTime(b.date), value: val }
            : null;
        })
        .filter((x): x is { time: Time; value: number } => x !== null);
      overlay.setData(overlayData);
    }

    chart.subscribeCrosshairMove((param) => {
      if (!param.time) {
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

    for (const c of el.querySelectorAll("canvas")) {
      c.setAttribute("aria-hidden", "true");
    }

    return () => {
      ro.disconnect();
      chart.remove();
      chartRef.current = null;
      mainSeriesRef.current = null;
      volumeSeriesRef.current = null;
      prevLenRef.current = 0;
    };
  }, [symbol, type, height, lines.length]);

  useEffect(() => {
    const main = mainSeriesRef.current;
    const vol = volumeSeriesRef.current;
    if (!main || !vol || !series.length) return;

    const map = new Map<string, Bar>();
    for (const b of series) map.set(String(toTime(b.date)), b);
    barMapRef.current = map;

    const seriesKey = `${symbol}|${type}|${series[0]?.date}`;
    const isOhlc = type === "candles" || type === "bar";
    const toPoint = (b: Bar) =>
      isOhlc
        ? {
            time: toTime(b.date),
            open: b.open ?? b.close,
            high: b.high ?? b.close,
            low: b.low ?? b.close,
            close: b.close,
          }
        : { time: toTime(b.date), value: b.close };

    if (prevKeyRef.current === seriesKey && series.length === prevLenRef.current + 1) {
      const last = series[series.length - 1];
      main.update(toPoint(last));
      vol.update({
        time: toTime(last.date),
        value: last.volume ?? 0,
        color: (last.close >= (last.open ?? last.close)) ? "rgba(34,197,94,0.3)" : "rgba(239,68,68,0.3)",
      });
    } else {
      main.setData(series.map(toPoint));
      vol.setData(
        series.map((b) => ({
          time: toTime(b.date),
          value: b.volume ?? 0,
          color: (b.close >= (b.open ?? b.close)) ? "rgba(34,197,94,0.3)" : "rgba(239,68,68,0.3)",
        }))
      );
      chartRef.current?.timeScale().fitContent();
    }
    prevKeyRef.current = seriesKey;
    prevLenRef.current = series.length;
  }, [symbol, type, series]);

  return (
    <div
      ref={containerRef}
      role="img"
      aria-label={`${symbol} interactive financial chart`}
      className="w-full rounded-md"
      style={{ height }}
    />
  );
}
