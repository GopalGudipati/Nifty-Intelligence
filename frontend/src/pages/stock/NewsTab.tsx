import { Action, Async, DataTable, Section, Sym } from "@/components/shared";
import { Canvas } from "@/components/shared/canvas";
import { api, refresh, useApi, type Json } from "@/lib/api";
import { drawSentiment } from "@/lib/charts/panels";
import { country, dateTime } from "@/lib/format";
import { cn } from "@/lib/utils";

const tone = (s: number | null) => (s == null ? "bg-muted-foreground" : s > 0.2 ? "bg-up" : s < -0.2 ? "bg-down" : "bg-muted-foreground");
/** Headlines come from outside; only web links are made clickable. */
const webLink = (url?: string) => (url && /^https?:\/\//i.test(url) ? url : undefined);

export function NewsTab({ symbol }: { symbol: string }) {
  const path = `/api/stocks/${encodeURIComponent(symbol)}`;
  const news = useApi(`${path}/news`);
  const peers = useApi(`${path}/correlated-peers`);
  return <>
    <Section title="News" actions={<Action run={async () => { await api.post(`${path}/news/refresh`); await refresh(`${path}/news`); }}>Refresh</Action>}>
      <Async q={news}>{(d) => {
        const items: Json[] = d.items ?? [];
        const scored = items.filter((i) => i.sentiment != null).sort((a, b) => String(a.published_at ?? "").localeCompare(String(b.published_at ?? "")));
        return <>
          {scored.length > 1 && <Canvas label="Headline sentiment over time" height={120} deps={[d]} draw={(c) => drawSentiment(c, scored)} />}
          {items.length ? <ul className="divide-y">{items.map((n, i) => (
            <li key={n.link ?? i} className="flex gap-3 py-3">
              <span aria-hidden className={cn("mt-1.5 size-2 shrink-0 rounded-full", tone(n.sentiment))} />
              <div className="min-w-0"><a href={webLink(n.link)} target="_blank" rel="noopener noreferrer" className="font-medium underline-offset-4 hover:underline">{n.title}</a>
                <p className="text-xs text-muted-foreground">{[n.publisher, n.published_at && dateTime(n.published_at)].filter(Boolean).join(" · ")}</p>
                {n.summary && <p className="mt-1 max-w-[72ch] text-muted-foreground">{n.summary}</p>}</div>
            </li>
          ))}</ul> : <p className="text-muted-foreground">No recent headlines. Refresh to check for new ones.</p>}
        </>;
      }}</Async>
    </Section>
    <Section title="Moves most like this stock"><Async q={peers} quiet>{(d) => <DataTable rows={d.peers ?? []} empty="No peer data." columns={[{ head: "Symbol", cell: (p) => <Sym s={p.symbol} /> }, { head: "Company", cell: (p) => p.name }, { head: "Sector", cell: (p) => p.sector }, { head: "Market", cell: (p) => country(p.country) }, { head: "Correlation", cell: (p) => p.correlation ?? "—" }]} />}</Async></Section>
  </>;
}
