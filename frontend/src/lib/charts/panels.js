/** Secondary canvas charts (backtest, options, portfolio, accuracy...). */
import { ch, cw, grid, ink, surface } from "./theme.js";

const DONUT_COLORS = ["#388bfd", "#2ea043", "#d29922", "#da3633", "#8957e5", "#39c5cf", "#db6d28", "#a371f7"];
const COLORS = ["#388bfd", "#2ea043", "#d29922", "#da3633", "#8957e5", "#39c5cf"];
const fmtN = (n) => new Intl.NumberFormat("en", { maximumFractionDigits: 0 }).format(n);

function color(v) {
  if (v === null || v === undefined) return grid();
  if (v >= 0) return `rgba(46,160,67,${(0.15 + 0.8 * v).toFixed(2)})`;
  return `rgba(218,54,51,${(0.15 + 0.8 * -v).toFixed(2)})`;
}

export function drawIndicator(canvas, lines, range) {
  const ctx = canvas.getContext("2d"), W = cw(canvas), H = ch(canvas);
  const [min, max] = range;
  const X = (i) => 8 + (i / (lines[0].data.length - 1)) * (W - 72);
  const Y = (v) => 8 + (1 - (v - min) / (max - min || 1)) * (H - 20);
  ctx.clearRect(0, 0, W, H);
  ctx.strokeStyle = grid(); ctx.fillStyle = "#8b98a5"; ctx.font = "11px system-ui";
  [min, (min + max) / 2, max].forEach((v) => {
    ctx.beginPath(); ctx.moveTo(8, Y(v)); ctx.lineTo(W - 64, Y(v)); ctx.stroke();
    ctx.fillText(v.toFixed(0), W - 56, Y(v) + 4);
  });
  for (const line of lines) {
    if (line.bars) {
      const slot = (W - 72) / Math.max(1, line.data.length - 1);
      line.data.forEach((v, i) => {
        if (v == null) return;
        ctx.fillStyle = v >= 0 ? "rgba(46,160,67,.7)" : "rgba(218,54,51,.7)";
        const h = Math.abs(Y(v) - Y(0));
        ctx.fillRect(X(i) - Math.max(1, slot * 0.3), v >= 0 ? Y(v) : Y(0), Math.max(1, slot * 0.6), Math.max(1, h));
      });
      continue;
    }
    ctx.beginPath();
    let started = false;
    line.data.forEach((v, i) => {
      if (v == null) return;
      started ? ctx.lineTo(X(i), Y(v)) : ctx.moveTo(X(i), Y(v));
      started = true;
    });
    ctx.strokeStyle = line.color; ctx.lineWidth = 1.5;
    ctx.setLineDash(line.dashed ? [5, 4] : []);
    ctx.stroke(); ctx.setLineDash([]);
    ctx.fillStyle = line.color;
    ctx.fillText(line.label, 12, 12 + lines.indexOf(line) * 13);
  }
}

export function drawEquity(canvas, equity) {
  const ctx = canvas.getContext("2d"), W = cw(canvas), H = ch(canvas);
  const vals = equity.flatMap((p) => [p.value, p.buyhold]);
  const min = Math.min(...vals), max = Math.max(...vals), span = max - min || 1;
  const x = (i) => 8 + (i / (equity.length - 1)) * (W - 72);
  const y = (v) => 10 + (1 - (v - min) / span) * (H - 36);
  ctx.clearRect(0, 0, W, H);
  ctx.strokeStyle = grid(); ctx.fillStyle = "#8b98a5"; ctx.font = "12px system-ui";
  for (let g = 0; g <= 4; g++) {
    const v = min + (span * g) / 4;
    ctx.beginPath(); ctx.moveTo(8, y(v)); ctx.lineTo(W - 64, y(v)); ctx.stroke();
    ctx.fillText(v.toFixed(0), W - 56, y(v) + 4);
  }
  const line = (key, color, dashed) => {
    ctx.beginPath();
    equity.forEach((p, i) => (i ? ctx.lineTo(x(i), y(p[key])) : ctx.moveTo(x(i), y(p[key]))));
    ctx.strokeStyle = color; ctx.lineWidth = 2;
    ctx.setLineDash(dashed ? [6, 5] : []);
    ctx.stroke(); ctx.setLineDash([]);
  };
  line("buyhold", "#8b98a5", true);
  line("value", "#2ea043", false);
  ctx.fillStyle = "#2ea043"; ctx.fillText("strategy", 12, 20);
  ctx.fillStyle = "#8b98a5"; ctx.fillText("buy & hold", 12, 36);
}

export function drawRatioTrend(canvas, finRows) {
  const series = [
    { label: "ROE %", color: "#388bfd", values: finRows.map((r) => r.equity ? (r.net_income ?? 0) / r.equity * 100 : null) },
    { label: "Debt/Equity %", color: "#d29922", values: finRows.map((r) => r.equity ? (r.total_debt ?? 0) / r.equity * 100 : null) },
  ];
  const ctx = canvas.getContext("2d"), W = cw(canvas), H = ch(canvas);
  ctx.clearRect(0, 0, W, H);
  ctx.font = "11px system-ui";
  series.forEach((s, si) => {
    const vals = s.values.filter((v) => v != null);
    if (vals.length < 2) return;
    const lo = Math.min(...vals), hi = Math.max(...vals), span = hi - lo || 1;
    const X = (i) => 8 + (i / (s.values.length - 1)) * (W - 90);
    const Y = (v) => 10 + (1 - (v - lo) / span) * (H - 30);
    ctx.beginPath();
    s.values.forEach((v, i) => { if (v != null) (i === 0 ? ctx.moveTo(X(i), Y(v)) : ctx.lineTo(X(i), Y(v))); });
    ctx.strokeStyle = s.color; ctx.lineWidth = 1.5; ctx.stroke();
    ctx.fillStyle = s.color;
    ctx.fillText(`${s.label} ${lo.toFixed(1)}–${hi.toFixed(1)}`, 10, 14 + si * 13);
  });
}

export function drawSentiment(canvas, points) {
  const ctx = canvas.getContext("2d"), W = cw(canvas), H = ch(canvas);
  const X = (i) => 8 + (i / Math.max(1, points.length - 1)) * (W - 72);
  const Y = (v) => 10 + (1 - (v + 1) / 2) * (H - 30);
  ctx.clearRect(0, 0, W, H);
  ctx.strokeStyle = grid(); ctx.fillStyle = "#8b98a5"; ctx.font = "12px system-ui";
  [1, 0, -1].forEach((v) => {
    ctx.beginPath(); ctx.moveTo(8, Y(v)); ctx.lineTo(W - 64, Y(v)); ctx.stroke();
    ctx.fillText(v > 0 ? "+" + v : "" + v, W - 56, Y(v) + 4);
  });
  ctx.beginPath();
  points.forEach((p, i) => (i ? ctx.lineTo(X(i), Y(p.sentiment)) : ctx.moveTo(X(i), Y(p.sentiment))));
  ctx.strokeStyle = "#388bfd"; ctx.lineWidth = 2; ctx.stroke();
  points.forEach((p, i) => {
    ctx.beginPath(); ctx.arc(X(i), Y(p.sentiment), 3, 0, Math.PI * 2);
    ctx.fillStyle = p.sentiment > 0.2 ? "#2ea043" : p.sentiment < -0.2 ? "#f85149" : "#8b98a5";
    ctx.fill();
  });
}

export function drawPredHistory(canvas, points) {
  const ctx = canvas.getContext("2d"), W = cw(canvas), H = ch(canvas);
  const vals = points.map((p) => p.change_pct);
  const min = Math.min(0, ...vals), max = Math.max(0, ...vals), span = max - min || 1;
  const X = (i) => 8 + (i / Math.max(1, points.length - 1)) * (W - 72);
  const Y = (v) => 10 + (1 - (v - min) / span) * (H - 30);
  ctx.clearRect(0, 0, W, H);
  ctx.strokeStyle = grid(); ctx.fillStyle = "#8b98a5"; ctx.font = "12px system-ui";
  [min, 0, max].forEach((v) => {
    ctx.beginPath(); ctx.moveTo(8, Y(v)); ctx.lineTo(W - 64, Y(v)); ctx.stroke();
    ctx.fillText(v.toFixed(1) + "%", W - 56, Y(v) + 4);
  });
  ctx.beginPath();
  points.forEach((p, i) => (i ? ctx.lineTo(X(i), Y(p.change_pct)) : ctx.moveTo(X(i), Y(p.change_pct))));
  ctx.strokeStyle = "#388bfd"; ctx.lineWidth = 2; ctx.stroke();
  points.forEach((p, i) => {
    ctx.beginPath(); ctx.arc(X(i), Y(p.change_pct), 3, 0, Math.PI * 2);
    ctx.fillStyle = p.source === "live" ? "#2ea043" : "#8b98a5";
    ctx.fill();
  });
}

export function drawIvHistory(canvas, history) {
  const ctx = canvas.getContext("2d"), W = cw(canvas), H = ch(canvas);
  const ivs = history.map((p) => p.iv_pct);
  const rvs = history.map((p) => p.rv_pct).filter((v) => v != null);
  const min = Math.min(...ivs, ...rvs), max = Math.max(...ivs, ...rvs), span = max - min || 1;
  const X = (i) => 8 + (i / Math.max(1, history.length - 1)) * (W - 72);
  const Y = (v) => 10 + (1 - (v - min) / span) * (H - 30);
  ctx.clearRect(0, 0, W, H);
  ctx.strokeStyle = grid(); ctx.fillStyle = "#8b98a5"; ctx.font = "12px system-ui";
  [min, (min + max) / 2, max].forEach((v) => {
    ctx.beginPath(); ctx.moveTo(8, Y(v)); ctx.lineTo(W - 64, Y(v)); ctx.stroke();
    ctx.fillText(v.toFixed(0) + "%", W - 56, Y(v) + 4);
  });
  const line = (key, color, dash) => {
    ctx.beginPath(); ctx.setLineDash(dash || []);
    history.forEach((p, i) => {
      if (p[key] == null) return;
      if (i === 0 || history[i - 1][key] == null) ctx.moveTo(X(i), Y(p[key]));
      else ctx.lineTo(X(i), Y(p[key]));
    });
    ctx.strokeStyle = color; ctx.lineWidth = 2; ctx.stroke(); ctx.setLineDash([]);
  };
  line("rv_pct", "#8b98a5", [5, 4]);
  line("iv_pct", "#388bfd", null);
  ctx.fillStyle = "#388bfd"; ctx.fillText("ATM IV", 12, 20);
  ctx.fillStyle = "#8b98a5"; ctx.fillText("realized vol 30d", 12, 36);
}

export function drawMonthlyReturns(canvas, equity) {
  const byMonth = new Map(), byMonthBh = new Map();
  for (const p of equity || []) {
    if (p.date && p.value != null) byMonth.set(p.date.slice(0, 7), p.value);
    if (p.date && p.buyhold != null) byMonthBh.set(p.date.slice(0, 7), p.buyhold);
  }
  const months = [...byMonth.keys()];
  if (months.length < 2 || !equity.length) return;
  const vals = months.map((m) => byMonth.get(m));
  const rets = vals.map((v, i) => (v / (i ? vals[i - 1] : equity[0].value) - 1) * 100);
  const bhVals = months.map((m) => byMonthBh.get(m));
  const bhBase = bhVals.find((v) => v != null) ?? equity[0].value;
  const bhRets = bhVals.map((v, i) => (v == null || (i && bhVals[i - 1] == null)) ? null
    : (v / (i ? bhVals[i - 1] : bhBase) - 1) * 100);
  const hasBh = bhRets.some((v) => v != null);
  const bi = rets.indexOf(Math.max(...rets)), wi = rets.indexOf(Math.min(...rets));
  canvas.title = `Best ${months[bi]} ${rets[bi].toFixed(1)}% · Worst ${months[wi]} ${rets[wi].toFixed(1)}%`;
  const ctx = canvas.getContext("2d"), W = cw(canvas), H = ch(canvas);
  const maxAbs = Math.max(...rets.map(Math.abs), ...bhRets.filter((v) => v != null).map(Math.abs), 0.01);
  const slot = (W - 72) / rets.length;
  const y0 = 14 + (H - 44) / 2;
  const Y = (v) => y0 - (v / maxAbs) * ((H - 44) / 2);
  ctx.clearRect(0, 0, W, H);
  ctx.strokeStyle = grid(); ctx.fillStyle = "#8b98a5"; ctx.font = "12px system-ui";
  ctx.beginPath(); ctx.moveTo(8, y0); ctx.lineTo(W - 64, y0); ctx.stroke();
  ctx.fillText(hasBh ? "monthly returns % (dots = buy & hold)" : "monthly returns %", 8, 12);
  rets.forEach((v, i) => {
    const x = 8 + i * slot;
    ctx.fillStyle = v >= 0 ? "rgba(46,160,67,.8)" : "rgba(248,81,73,.8)";
    ctx.fillRect(x + 1, Math.min(y0, Y(v)), Math.max(1, slot - 2), Math.abs(Y(v) - y0));
    if (i === 0 || i === rets.length - 1 || rets.length <= 24) {
      ctx.fillStyle = "#8b98a5";
      ctx.fillText(months[i], x + 1, H - 6);
    }
  });
  if (hasBh) {
    ctx.fillStyle = ink();
    bhRets.forEach((v, i) => {
      if (v == null) return;
      ctx.beginPath(); ctx.arc(8 + i * slot + slot / 2, Y(v), 2.5, 0, Math.PI * 2); ctx.fill();
    });
  }
}

export function drawIvSurface(canvas, surface) {
  const usable = (surface || []).filter((s) => (s.points || []).length >= 2);
  if (!usable.length) return;
  const ctx = canvas.getContext("2d"), W = cw(canvas), H = ch(canvas);
  const strikes = usable.flatMap((s) => s.points.map((p) => p.strike));
  const ivs = usable.flatMap((s) => s.points.flatMap((p) => [p.call_iv_pct, p.put_iv_pct]).filter((v) => v != null));
  if (!ivs.length) return;
  const minX = Math.min(...strikes), maxX = Math.max(...strikes);
  let minY = Math.min(...ivs), maxY = Math.max(...ivs);
  const pad = (maxY - minY) * 0.15 || 1;
  minY -= pad; maxY += pad;
  const X = (v) => 8 + ((v - minX) / (maxX - minX || 1)) * (W - 72);
  const Y = (v) => 10 + (1 - (v - minY) / (maxY - minY)) * (H - 36);
  ctx.clearRect(0, 0, W, H);
  ctx.strokeStyle = grid(); ctx.fillStyle = "#8b98a5"; ctx.font = "12px system-ui";
  [minY, (minY + maxY) / 2, maxY].forEach((v) => {
    ctx.beginPath(); ctx.moveTo(8, Y(v)); ctx.lineTo(W - 64, Y(v)); ctx.stroke();
    ctx.fillText(v.toFixed(0) + "%", W - 56, Y(v) + 4);
  });
  const colors = ["#388bfd", "#d29922", "#2ea043", "#bc8cff"];
  usable.forEach((s, ei) => {
    const color = colors[ei % colors.length];
    const line = (key, dashed) => {
      ctx.beginPath(); ctx.setLineDash(dashed ? [5, 4] : []);
      let started = false;
      for (const p of s.points) {
        if (p[key] == null) { started = false; continue; }
        started ? ctx.lineTo(X(p.strike), Y(p[key])) : ctx.moveTo(X(p.strike), Y(p[key]));
        started = true;
      }
      ctx.strokeStyle = color; ctx.lineWidth = 2; ctx.stroke(); ctx.setLineDash([]);
    };
    line("call_iv_pct", false);
    line("put_iv_pct", true);
    ctx.fillStyle = color;
    ctx.fillText(`${s.expiry} (${s.days_to_expiry ?? "?"}d)`, 12, 20 + ei * 16);
  });
}

export function drawIvSkew(canvas, chain) {
  const pts = (rows) => (rows || []).filter((r) => r.implied_volatility_pct != null)
    .map((r) => [r.strike, r.implied_volatility_pct]);
  const callPts = pts(chain.calls), putPts = pts(chain.puts);
  if (callPts.length < 2 && putPts.length < 2) return;  // canvas stays hidden
  const ctx = canvas.getContext("2d"), W = cw(canvas), H = ch(canvas);
  const all = [...callPts, ...putPts];
  const xs = all.map((p) => p[0]), ys = all.map((p) => p[1]);
  const minX = Math.min(...xs), maxX = Math.max(...xs);
  const minY = Math.min(...ys), maxY = Math.max(...ys), spanY = maxY - minY || 1;
  const X = (v) => 8 + ((v - minX) / (maxX - minX || 1)) * (W - 72);
  const Y = (v) => 10 + (1 - (v - minY) / spanY) * (H - 30);
  ctx.clearRect(0, 0, W, H);
  ctx.strokeStyle = grid(); ctx.fillStyle = "#8b98a5"; ctx.font = "12px system-ui";
  [minY, maxY].forEach((v) => {
    ctx.beginPath(); ctx.moveTo(8, Y(v)); ctx.lineTo(W - 64, Y(v)); ctx.stroke();
    ctx.fillText(v.toFixed(0) + "%", W - 56, Y(v) + 4);
  });
  // Spot marker.
  if (chain.current_price >= minX && chain.current_price <= maxX) {
    ctx.strokeStyle = "#d29922"; ctx.beginPath();
    ctx.moveTo(X(chain.current_price), 6); ctx.lineTo(X(chain.current_price), H - 16); ctx.stroke();
    ctx.fillStyle = "#d29922"; ctx.fillText("spot", X(chain.current_price) + 4, 16);
  }
  const line = (points, color) => {
    ctx.beginPath();
    points.forEach((p, i) => (i ? ctx.lineTo(X(p[0]), Y(p[1])) : ctx.moveTo(X(p[0]), Y(p[1]))));
    ctx.strokeStyle = color; ctx.lineWidth = 2; ctx.stroke();
  };
  line(putPts, "#f85149");
  line(callPts, "#2ea043");
  ctx.font = "12px system-ui";
  ctx.fillStyle = "#2ea043"; ctx.fillText("call IV", 12, 20);
  ctx.fillStyle = "#f85149"; ctx.fillText("put IV", 70, 20);
}

export function drawDonut(canvas, entries) {
  const ctx = canvas.getContext("2d");
  const cx = cw(canvas) / 2, cy = ch(canvas) / 2, r = Math.min(cx, cy) - 8;
  ctx.clearRect(0, 0, cw(canvas), ch(canvas));
  const total = entries.reduce((s, e) => s + e.value, 0) || 1;
  let angle = -Math.PI / 2;
  entries.forEach((e, i) => {
    const slice = (e.value / total) * Math.PI * 2;
    ctx.beginPath();
    ctx.moveTo(cx, cy);
    ctx.arc(cx, cy, r, angle, angle + slice);
    ctx.closePath();
    ctx.fillStyle = DONUT_COLORS[i % DONUT_COLORS.length];
    ctx.fill();
    angle += slice;
  });
  ctx.beginPath();
  ctx.arc(cx, cy, r * 0.55, 0, Math.PI * 2);
  ctx.fillStyle = surface();
  ctx.fill();
}

export function drawRiskCurve(canvas, curve) {
  const ctx = canvas.getContext("2d"), W = cw(canvas), H = ch(canvas);
  const vals = curve.flatMap((p) => (p.buyhold != null ? [p.value, p.buyhold] : [p.value]));
  const min = Math.min(...vals), max = Math.max(...vals), span = max - min || 1;
  const X = (i) => 8 + (i / (curve.length - 1)) * (W - 72);
  const Y = (v) => 10 + (1 - (v - min) / span) * (H - 30);
  ctx.clearRect(0, 0, W, H);
  ctx.strokeStyle = grid(); ctx.fillStyle = "#8b98a5"; ctx.font = "12px system-ui";
  for (let g = 0; g <= 4; g++) {
    const v = min + (span * g) / 4;
    ctx.beginPath(); ctx.moveTo(8, Y(v)); ctx.lineTo(W - 64, Y(v)); ctx.stroke();
    ctx.fillText(v.toFixed(0), W - 56, Y(v) + 4);
  }
  ctx.beginPath();
  curve.forEach((p, i) => (i ? ctx.lineTo(X(i), Y(p.value)) : ctx.moveTo(X(i), Y(p.value))));
  ctx.strokeStyle = "#388bfd"; ctx.lineWidth = 2; ctx.stroke();
  if (curve[0] && curve[0].buyhold != null) {
    ctx.beginPath();
    curve.forEach((p, i) => (i ? ctx.lineTo(X(i), Y(p.buyhold)) : ctx.moveTo(X(i), Y(p.buyhold))));
    ctx.strokeStyle = "#8b98a5"; ctx.setLineDash([6, 5]); ctx.stroke(); ctx.setLineDash([]);
  }
}

export function drawFrontier(canvas, frontier, current, optimized) {
  const ctx = canvas.getContext("2d"), W = cw(canvas), H = ch(canvas);
  const pts = [...frontier.map((f) => [f.vol_pct, f.return_pct]), [current.vol_pct, current.expected_return_pct], [optimized.vol_pct, optimized.expected_return_pct]];
  const minX = Math.min(...pts.map((p) => p[0])) * 0.9, maxX = Math.max(...pts.map((p) => p[0])) * 1.05 || 1;
  const minY = Math.min(...pts.map((p) => p[1])), maxY = Math.max(...pts.map((p) => p[1]));
  const X = (v) => 44 + ((v - minX) / (maxX - minX || 1)) * (W - 60);
  const Y = (v) => H - 26 - ((v - minY) / (maxY - minY || 1)) * (H - 40);
  ctx.clearRect(0, 0, W, H);
  ctx.strokeStyle = grid(); ctx.fillStyle = "#8b98a5"; ctx.font = "11px system-ui";
  ctx.strokeRect(44, 8, W - 60, H - 34);
  ctx.fillText("volatility % →", W - 120, H - 8);
  ctx.fillText("return % ↑", 4, 14);
  ctx.beginPath();
  frontier.forEach((f, i) => (i ? ctx.lineTo(X(f.vol_pct), Y(f.return_pct)) : ctx.moveTo(X(f.vol_pct), Y(f.return_pct))));
  ctx.strokeStyle = "#388bfd"; ctx.lineWidth = 2; ctx.stroke();
  const dot = (m, color, label) => {
    ctx.beginPath(); ctx.arc(X(m.vol_pct), Y(m.expected_return_pct), 5, 0, Math.PI * 2);
    ctx.fillStyle = color; ctx.fill();
    ctx.fillText(label, X(m.vol_pct) + 8, Y(m.expected_return_pct) - 6);
  };
  dot(current, "#da3633", "current");
  dot(optimized, "#2ea043", "optimized");
}

export function drawSparkline(canvas, data, up) {
  const ctx = canvas.getContext("2d"), w = cw(canvas), h = ch(canvas);
  const min = Math.min(...data), max = Math.max(...data), range = max - min || 1;
  ctx.clearRect(0, 0, w, h);
  ctx.beginPath();
  data.forEach((v, i) => {
    const x = (i / (data.length - 1)) * w, y = h - ((v - min) / range) * (h - 4) - 2;
    i ? ctx.lineTo(x, y) : ctx.moveTo(x, y);
  });
  ctx.strokeStyle = up ? "#2ea043" : "#da3633";
  ctx.lineWidth = 1.5; ctx.stroke();
}

export function drawRRG(canvas, sectors) {
  if (!sectors.length) return;
  const ctx = canvas.getContext("2d"), W = cw(canvas), H = ch(canvas);
  const xs = sectors.map((s) => s.rs_ratio), ys = sectors.map((s) => s.rs_momentum);
  let minX = Math.min(100, ...xs), maxX = Math.max(100, ...xs);
  let minY = Math.min(100, ...ys), maxY = Math.max(100, ...ys);
  const padX = (maxX - minX) * 0.12 || 1, padY = (maxY - minY) * 0.12 || 1;
  minX -= padX; maxX += padX; minY -= padY; maxY += padY;
  const X = (v) => 8 + ((v - minX) / (maxX - minX)) * (W - 72);
  const Y = (v) => 10 + (1 - (v - minY) / (maxY - minY)) * (H - 36);
  ctx.clearRect(0, 0, W, H);
  ctx.strokeStyle = grid(); ctx.fillStyle = "#8b98a5"; ctx.font = "12px system-ui";
  ctx.beginPath(); ctx.moveTo(X(100), Y(minY)); ctx.lineTo(X(100), Y(maxY)); ctx.stroke();
  ctx.beginPath(); ctx.moveTo(X(minX), Y(100)); ctx.lineTo(X(maxX), Y(100)); ctx.stroke();
  ctx.fillText("Leading", X(100) + 6, Y(maxY) + 12);
  ctx.fillText("Weakening", X(100) + 6, Y(minY) - 6);
  ctx.fillText("Lagging", X(minX) + 6, Y(minY) - 6);
  ctx.fillText("Improving", X(minX) + 6, Y(maxY) + 12);
  ctx.fillText("RS-Ratio →", W - 120, H - 4);
  const colors = { Leading: "#2ea043", Weakening: "#d29922", Lagging: "#f85149", Improving: "#58a6ff" };
  for (const s of sectors) {
    ctx.beginPath(); ctx.arc(X(s.rs_ratio), Y(s.rs_momentum), 5, 0, Math.PI * 2);
    ctx.fillStyle = colors[s.quadrant] || "#8b98a5"; ctx.fill();
    ctx.fillStyle = ink();
    ctx.fillText(s.sector, X(s.rs_ratio) + 8, Y(s.rs_momentum) + 4);
  }
}

export function drawCalChart(canvas, byHorizon) {
  const entries = Object.entries(byHorizon || {})
    .filter(([, a]) => a.coverage_pct != null)
    .sort((a, b) => parseInt(a[0], 10) - parseInt(b[0], 10));
  if (!entries.length) return;
  const ctx = canvas.getContext("2d"), W = cw(canvas), H = ch(canvas);
  const slot = (W - 72) / entries.length;
  const Y = (v) => 14 + (1 - v / 100) * (H - 44);
  ctx.clearRect(0, 0, W, H);
  ctx.strokeStyle = grid(); ctx.fillStyle = "#8b98a5"; ctx.font = "12px system-ui";
  [0, 50, 80, 100].forEach((v) => {
    ctx.beginPath(); ctx.moveTo(8, Y(v)); ctx.lineTo(W - 64, Y(v)); ctx.stroke();
    ctx.fillText(v + "%", W - 56, Y(v) + 4);
  });
  ctx.strokeStyle = "#d29922"; ctx.setLineDash([5, 4]);
  ctx.beginPath(); ctx.moveTo(8, Y(80)); ctx.lineTo(W - 64, Y(80)); ctx.stroke();
  ctx.setLineDash([]);
  ctx.fillStyle = "#d29922"; ctx.fillText("target 80%", 12, Y(80) - 6);
  entries.forEach(([h, a], i) => {
    const x = 8 + i * slot;
    ctx.fillStyle = a.coverage_pct >= 70 && a.coverage_pct <= 90
      ? "rgba(46,160,67,.8)" : "rgba(248,81,73,.8)";
    ctx.fillRect(x + 2, Y(a.coverage_pct), Math.max(1, slot - 4), Y(0) - Y(a.coverage_pct));
    ctx.fillStyle = "#8b98a5";
    ctx.fillText(`${h}d`, x + 2, H - 4);
  });
}

export function drawGrowth(canvas, yearly) {
  const ctx = canvas.getContext("2d"), W = cw(canvas), H = ch(canvas);
  const vals = yearly.flatMap((p) => [p.value, p.invested]);
  const min = 0, max = Math.max(...vals) || 1;
  const X = (i) => 8 + (i / Math.max(1, yearly.length - 1)) * (W - 72);
  const Y = (v) => 10 + (1 - (v - min) / (max - min || 1)) * (H - 30);
  ctx.clearRect(0, 0, W, H);
  ctx.strokeStyle = grid(); ctx.fillStyle = "#8b98a5"; ctx.font = "12px system-ui";
  for (let g = 0; g <= 4; g++) {
    const v = min + (max * g) / 4;
    ctx.beginPath(); ctx.moveTo(8, Y(v)); ctx.lineTo(W - 64, Y(v)); ctx.stroke();
    ctx.fillText(fmtN(v), W - 56, Y(v) + 4);
  }
  const line = (key, color, dashed) => {
    ctx.beginPath();
    yearly.forEach((p, i) => (i ? ctx.lineTo(X(i), Y(p[key])) : ctx.moveTo(X(i), Y(p[key]))));
    ctx.strokeStyle = color; ctx.lineWidth = 2;
    ctx.setLineDash(dashed ? [6, 5] : []); ctx.stroke(); ctx.setLineDash([]);
  };
  line("invested", "#8b98a5", true);
  line("value", "#2ea043", false);
}

export function drawCompare(canvas, d) {
  const ctx = canvas.getContext("2d"), W = cw(canvas), H = ch(canvas);
  const all = Object.values(d.series).flat();
  const min = Math.min(...all, 100), max = Math.max(...all, 100), span = max - min || 1;
  const X = (i) => 8 + (i / (d.dates.length - 1)) * (W - 72);
  const Y = (v) => 10 + (1 - (v - min) / span) * (H - 30);
  ctx.clearRect(0, 0, W, H);
  ctx.strokeStyle = grid(); ctx.fillStyle = "#8b98a5"; ctx.font = "12px system-ui";
  for (let g = 0; g <= 4; g++) {
    const v = min + (span * g) / 4;
    ctx.beginPath(); ctx.moveTo(8, Y(v)); ctx.lineTo(W - 64, Y(v)); ctx.stroke();
    ctx.fillText(v.toFixed(0), W - 56, Y(v) + 4);
  }
  ctx.strokeStyle = "#59636e";
  ctx.beginPath(); ctx.moveTo(8, Y(100)); ctx.lineTo(W - 64, Y(100)); ctx.stroke();
  d.symbols.forEach((sym, si) => {
    ctx.beginPath();
    d.series[sym].forEach((v, i) => (i ? ctx.lineTo(X(i), Y(v)) : ctx.moveTo(X(i), Y(v))));
    ctx.strokeStyle = COLORS[si % COLORS.length];
    ctx.lineWidth = 2;
    ctx.stroke();
    ctx.fillStyle = COLORS[si % COLORS.length];
    ctx.fillText(sym, 12, 20 + si * 14);
  });
}

export function drawCorrelations(canvas, d, onHover) {
  const ctx = canvas.getContext("2d");
  const n = d.symbols.length;
  const left = 64, top = 64, plot = Math.min(cw(canvas) - left - 16, ch(canvas) - top - 16);
  const cell = plot / n;
  ctx.clearRect(0, 0, cw(canvas), ch(canvas));
  ctx.font = "10px system-ui";
  d.matrix.forEach((row, i) => {
    row.forEach((v, j) => {
      ctx.fillStyle = color(v);
      ctx.fillRect(left + j * cell, top + i * cell, Math.max(1, cell - 1), Math.max(1, cell - 1));
    });
  });
  ctx.fillStyle = "#8b98a5";
  d.symbols.forEach((s, i) => {
    ctx.save();
    ctx.translate(left + i * cell + cell / 2, top - 6);
    ctx.rotate(-Math.PI / 4);
    ctx.textAlign = "left";
    ctx.fillText(s, 0, 0);
    ctx.restore();
    ctx.textAlign = "right";
    ctx.fillText(s, left - 6, top + i * cell + cell / 2 + 3);
  });
  canvas.onmousemove = (e) => {
    const rect = canvas.getBoundingClientRect();
    const sx = (e.clientX - rect.left) * (cw(canvas) / rect.width);
    const sy = (e.clientY - rect.top) * (ch(canvas) / rect.height);
    const j = Math.floor((sx - left) / cell), i = Math.floor((sy - top) / cell);
    if (i < 0 || j < 0 || i >= n || j >= n) { onHover(""); return; }
    const v = d.matrix[i][j];
    onHover(`${d.symbols[i]} × ${d.symbols[j]}: ${v === null ? "—" : v.toFixed(2)}`);
  };
}

export function drawPayoff(canvas, { lo, hi, spot, pts, ptsNow, ptsMid, minP, maxP, bes }) {
  const ctx = canvas.getContext("2d"), W = cw(canvas), H = ch(canvas);
  const min = Math.min(0, minP), max = Math.max(0, maxP), span = max - min || 1;
  const X = (s) => 8 + ((s - lo) / (hi - lo || 1)) * (W - 72);
  const Y = (v) => 10 + (1 - (v - min) / span) * (H - 36);
  ctx.clearRect(0, 0, W, H);
  ctx.strokeStyle = grid(); ctx.fillStyle = "#8b98a5"; ctx.font = "12px system-ui";
  ctx.beginPath(); ctx.moveTo(8, Y(0)); ctx.lineTo(W - 64, Y(0)); ctx.stroke();
  ctx.fillText(lo.toFixed(0), 8, H - 6);
  ctx.fillText(hi.toFixed(0), W - 64, H - 6);
  if (spot >= lo && spot <= hi) {
    ctx.strokeStyle = "#d29922"; ctx.setLineDash([4, 4]);
    ctx.beginPath(); ctx.moveTo(X(spot), 10); ctx.lineTo(X(spot), H - 26); ctx.stroke();
    ctx.setLineDash([]);
    ctx.fillStyle = "#d29922"; ctx.fillText("spot", X(spot) + 4, 20);
  }
  const drawCurve = (arr, color, dash) => {
    ctx.beginPath();
    arr.forEach(([s, v], i) => (i ? ctx.lineTo(X(s), Y(v)) : ctx.moveTo(X(s), Y(v))));
    ctx.strokeStyle = color; ctx.lineWidth = 2; ctx.setLineDash(dash || []); ctx.stroke();
    ctx.setLineDash([]);
  };
  drawCurve(ptsMid, "#f778ba", [2, 3]);
  drawCurve(ptsNow, "#bc8cff", [6, 4]);
  drawCurve(pts, "#388bfd", []);
  ctx.fillStyle = "#f85149";
  for (const b of bes) {
    ctx.beginPath(); ctx.arc(X(b), Y(0), 4, 0, Math.PI * 2); ctx.fill();
  }
  ctx.fillStyle = "#8b98a5";
  ctx.fillText("— at expiry   - - now (BS)   · · mid-life (BS, spot held, decay only)", 12, 20);
}
