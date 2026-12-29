import { useState } from "react";
import { Async, Change, DataTable, Page, Section, Signal, Stats } from "@/components/shared";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api, useApi, type Json } from "@/lib/api";
import { money, pct } from "@/lib/format";

export default function Predictions() {
  const [symbol, setSymbol] = useState("NIFTY");
  const [predData, setPredData] = useState<Json | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const sym = symbol.trim().toUpperCase() || "NIFTY";
  const layoutsQ = useApi("/api/layouts");

  const generate = async () => {
    setLoading(true);
    setError(null);
    try {
      setPredData(await api.get(`/api/stocks/${encodeURIComponent(sym)}/prediction`));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to generate prediction");
    } finally {
      setLoading(false);
    }
  };

  const symbolLayouts = (layoutsQ.data?.layouts ?? []).filter(
    (l: Json) => !l.symbol || String(l.symbol).toUpperCase() === sym,
  );

  return (
    <Page
      title="Predictions"
      description="Select a stock or index and click Generate to run on-demand statistical forecasts. An estimate, not financial advice."
    >
      <Section
        title="On-Demand Forecast"
        actions={
          <div className="flex items-center gap-2">
            <Input
              aria-label="Symbol"
              className="w-40 uppercase"
              placeholder="e.g. NIFTY, RELIANCE"
              value={symbol}
              onChange={(e) => setSymbol(e.target.value.toUpperCase())}
              onKeyDown={(e) => e.key === "Enter" && generate()}
            />
            <Button onClick={generate} disabled={loading}>
              {loading ? "Generating…" : "Generate"}
            </Button>
          </div>
        }
      >
        {error && <p className="text-sm text-destructive">{error}</p>}
        {!predData && !loading && !error && (
          <p className="text-sm text-muted-foreground">
            Enter a symbol (e.g. <code>NIFTY</code>, <code>RELIANCE</code>, <code>TCS</code>) and click <strong>Generate</strong>.
          </p>
        )}
        {predData && (
          <>
            <Stats
              items={[
                ["Symbol", predData.symbol],
                ["Current price", money(predData.current_price, predData.currency ?? "INR")],
                ["Signal", <Signal value={predData.signal} />],
                ["Confidence", predData.confidence ?? "—"],
              ]}
            />
            <DataTable
              rows={predData.predictions ?? []}
              rowKey={(r) => r.horizon_days}
              columns={[
                { head: "Horizon", cell: (r) => `${r.horizon_days}d` },
                { head: "Predicted", cell: (r) => money(r.predicted_price, predData.currency ?? "INR") },
                { head: "Change", cell: (r) => <Change value={r.change_pct} /> },
                {
                  head: "80% range",
                  cell: (r) =>
                    `${money(r.low, predData.currency ?? "INR")} – ${money(r.high, predData.currency ?? "INR")}`,
                },
                { head: "Signal", cell: (r) => <Signal value={predData.signals?.[String(r.horizon_days)] ?? predData.signal} /> },
                {
                  head: "Past accuracy",
                  cell: (r) => pct(predData.backtest?.ensemble_by_horizon?.[r.horizon_days]?.directional_accuracy_pct),
                },
              ]}
            />
          </>
        )}
      </Section>

      <Section title={`Chart Layouts (${sym})`}>
        <Async q={layoutsQ} rows={3}>
          {() => (
            <DataTable
              rows={symbolLayouts}
              empty={`No saved chart layouts for ${sym}.`}
              columns={[
                { head: "Name", cell: (r) => r.name },
                { head: "Symbol", cell: (r) => r.symbol ?? sym },
                { head: "Range", cell: (r) => r.range ?? "—" },
                { head: "Indicators", cell: (r) => (r.indicators ?? []).join(", ") || "—" },
              ]}
            />
          )}
        </Async>
      </Section>
    </Page>
  );
}
