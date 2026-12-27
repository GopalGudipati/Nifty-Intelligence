/** Per-bar technical indicators; leading bars without enough data are null. */

export function smaValues(closes, period) {
  return closes.map((_, i) => {
    if (i + 1 < period) return null;
    let s = 0;
    for (let j = i - period + 1; j <= i; j++) s += closes[j];
    return s / period;
  });
}

export function emaSeries(vals, period) {
  const k = 2 / (period + 1);
  const out = new Array(vals.length).fill(null);
  let seed = null, seedCount = 0, sum = 0;
  vals.forEach((v, i) => {
    if (v == null) return;
    if (seed === null) {
      sum += v; seedCount++;
      if (seedCount === period) { seed = sum / period; out[i] = seed; }
    } else {
      seed = v * k + seed * (1 - k);
      out[i] = seed;
    }
  });
  return out;
}

export function bbValues(closes, period = 20, mult = 2) {
  const mid = smaValues(closes, period);
  const upper = new Array(closes.length).fill(null), lower = new Array(closes.length).fill(null);
  for (let i = period - 1; i < closes.length; i++) {
    let s = 0;
    for (let j = i - period + 1; j <= i; j++) s += closes[j];
    const m = s / period;
    let v = 0;
    for (let j = i - period + 1; j <= i; j++) v += (closes[j] - m) ** 2;
    const sd = Math.sqrt(v / period);
    upper[i] = m + mult * sd; lower[i] = m - mult * sd;
  }
  return { mid, upper, lower };
}

export function vwapValues(series) {
  let cumPV = 0, cumV = 0;
  return series.map((p) => {
    const tp = ((p.high ?? p.close) + (p.low ?? p.close) + p.close) / 3;
    const vol = p.volume || 0;
    cumPV += tp * vol; cumV += vol;
    return cumV > 0 ? cumPV / cumV : null;
  });
}

export function stochSeries(series, kPeriod = 14, dPeriod = 3) {
  const k = new Array(series.length).fill(null);
  for (let i = kPeriod - 1; i < series.length; i++) {
    let hh = -Infinity, ll = Infinity;
    for (let j = i - kPeriod + 1; j <= i; j++) {
      hh = Math.max(hh, series[j].high ?? series[j].close);
      ll = Math.min(ll, series[j].low ?? series[j].close);
    }
    k[i] = hh === ll ? 50 : ((series[i].close - ll) / (hh - ll)) * 100;
  }
  const d = new Array(series.length).fill(null);
  for (let i = dPeriod - 1; i < series.length; i++) {
    let s = 0, ok = true;
    for (let j = i - dPeriod + 1; j <= i; j++) { if (k[j] == null) { ok = false; break; } s += k[j]; }
    if (ok) d[i] = s / dPeriod;
  }
  return { k, d };
}

export function atrSeries(series, period = 14) {
  const trs = series.map((p, i) => {
    const h = p.high ?? p.close, l = p.low ?? p.close;
    if (i === 0) return h - l;
    const pc = series[i - 1].close;
    return Math.max(h - l, Math.abs(h - pc), Math.abs(l - pc));
  });
  return emaSeries(trs, period);
}

export function rsiSeries(closes, period = 14) {
  const out = new Array(closes.length).fill(null);
  if (closes.length <= period) return out;
  let g = 0, l = 0;
  for (let i = 1; i <= period; i++) {
    const d = closes[i] - closes[i - 1];
    g += Math.max(d, 0); l += Math.max(-d, 0);
  }
  g /= period; l /= period;
  out[period] = l === 0 ? 100 : 100 - 100 / (1 + g / l);
  for (let i = period + 1; i < closes.length; i++) {
    const d = closes[i] - closes[i - 1];
    g = (g * (period - 1) + Math.max(d, 0)) / period;
    l = (l * (period - 1) + Math.max(-d, 0)) / period;
    out[i] = l === 0 ? 100 : 100 - 100 / (1 + g / l);
  }
  return out;
}
