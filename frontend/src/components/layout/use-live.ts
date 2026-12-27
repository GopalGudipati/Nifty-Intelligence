import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { refresh, useApi, type Json } from "@/lib/api";

const SEEN_KEY = "triggeredAlertsSeen";

function announce(title: string, body: string, go: () => void) {
  if ("Notification" in window && Notification.permission === "granted") {
    const n = new Notification(title, { body });
    n.onclick = () => { window.focus(); go(); };
  } else toast(title, { description: body, duration: 9000, action: { label: "Open", onClick: go } });
}

/** Server-sent events: notifications and live-feed status. */
export function useStream(navigate: (to: string) => void): string {
  const [status, setStatus] = useState("");
  const nav = useRef(navigate);
  nav.current = navigate;
  useEffect(() => {
    const es = new EventSource("/api/stream");
    es.addEventListener("notification", (e) => {
      try {
        const d = JSON.parse((e as MessageEvent).data);
        announce(d.title, d.body, () => nav.current(d.link || "/notifications"));
        void refresh("/api/notifications");
      } catch { /* ignore malformed events */ }
    });
    es.addEventListener("feed_status", (e) => {
      try {
        const raw = JSON.parse((e as MessageEvent).data);
        const s = raw.data || raw;
        const name = s.provider || "Live feed";
        setStatus(s.stale ? `${name}: stale or disconnected, reconnecting automatically`
          : s.reconnecting ? `${name}: reconnecting (attempt ${s.attempts || 1})` : "");
      } catch { /* ignore malformed events */ }
    });
    es.onerror = () => setStatus("Live updates interrupted. Reconnecting automatically.");
    es.onopen = () => setStatus("");
    return () => es.close();
  }, []);
  return status;
}

/** Menu badge counts, plus a one-time notice for each newly triggered alert. */
export function useBadges(navigate: (to: string) => void) {
  const alerts = useApi("/api/alerts", { every: 10_000 });
  const unread = useApi("/api/notifications?unread=1&limit=1", { every: 10_000 });
  const nav = useRef(navigate);
  nav.current = navigate;
  useEffect(() => {
    if (!Array.isArray(alerts.data)) return;
    try {
      const stored = localStorage.getItem(SEEN_KEY);
      const seen = new Set<number>(JSON.parse(stored || "[]"));
      const fresh = alerts.data.filter((a: Json) => a.status === "triggered" && !seen.has(a.id));
      fresh.forEach((a: Json) => {
        seen.add(a.id);
        // The first visit only records the backlog instead of announcing it.
        if (stored) announce(`Price alert: ${a.symbol}`, `${a.condition} ${a.target_price}, now ${a.current_price}`, () => nav.current("/alerts"));
      });
      if (fresh.length || !stored) localStorage.setItem(SEEN_KEY, JSON.stringify([...seen]));
    } catch { /* storage unavailable */ }
  }, [alerts.data]);
  return {
    alerts: Array.isArray(alerts.data) ? alerts.data.filter((a: Json) => a.status === "watching").length : 0,
    notifications: unread.data?.unread_count ?? 0,
  };
}

const GO: Record<string, string> = { d: "/digest", p: "/predictions", s: "/screener", a: "/alerts", n: "/notifications", h: "/", m: "/", c: "/correlations" };

/** "/" search, "g" then a letter to jump, "t" theme, "?" help. */
export function useShortcuts(actions: { navigate: (to: string) => void; search: () => void; theme: () => void; help: () => void }) {
  const ref = useRef(actions);
  ref.current = actions;
  useEffect(() => {
    let pending = 0;
    const onKey = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement;
      if (e.metaKey || e.ctrlKey || e.altKey || target.closest("input, select, textarea, [role=dialog]")) return;
      if (Date.now() - pending < 1000) {
        pending = 0;
        const to = GO[e.key.toLowerCase()];
        if (to) ref.current.navigate(to);
      } else if (e.key === "/") { e.preventDefault(); ref.current.search(); }
      else if (e.key === "g") pending = Date.now();
      else if (e.key === "t") ref.current.theme();
      else if (e.key === "?") ref.current.help();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);
}
