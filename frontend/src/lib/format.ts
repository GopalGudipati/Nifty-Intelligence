type Num = number | null | undefined;

export const DASH = "—";

export const money = (n: Num, currency?: string) =>
  n == null ? DASH : new Intl.NumberFormat("en", { style: "currency", currency: currency || "USD", maximumFractionDigits: 2 }).format(n);

export const moneyCompact = (n: Num, currency?: string) =>
  n == null ? DASH : new Intl.NumberFormat("en", { style: "currency", currency: currency || "USD", notation: "compact", maximumFractionDigits: 2 }).format(n);

export const compact = (n: Num) =>
  n == null ? DASH : new Intl.NumberFormat("en", { notation: "compact", maximumFractionDigits: 1 }).format(n);

export const number = (n: Num, digits = 2) =>
  n == null ? DASH : Number(n).toLocaleString("en", { maximumFractionDigits: digits });

export const signed = (n: Num, suffix = "") =>
  n == null ? DASH : `${n >= 0 ? "+" : ""}${Number(n).toFixed(2)}${suffix}`;

export const pct = (n: Num) => (n == null ? DASH : `${n}%`);

export const dateTime = (iso?: string | null) => (iso ? new Date(iso).toLocaleString() : DASH);

export const country = (code?: string) => (code === "IN" ? "India" : code === "US" ? "US" : code || DASH);

export const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;
