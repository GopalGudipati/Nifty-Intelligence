import { useState } from "react";
import { Async, MarketSelect, Page, Section, Segmented } from "@/components/shared";
import { Canvas } from "@/components/shared/canvas";
import { useApi } from "@/lib/api";
import { drawCorrelations } from "@/lib/charts/panels";

export default function Correlations() {
  const [market, setMarket] = useState("US"); // all markets takes many minutes on a cold server
  const [lookback, setLookback] = useState("252");
  const [tip, setTip] = useState("");
  const q = useApi(`/api/correlations?market=${market}&lookback=${lookback}`);
  return (
    <Page title="Correlations" description="How closely daily returns move together. Green pairs move together, red pairs move opposite." actions={<>
      <MarketSelect value={market} onValue={setMarket} />
      <Segmented label="Trading days" options={[["63", "63d"], ["252", "252d"], ["504", "504d"]]} value={lookback} onValue={setLookback} />
    </>}>
      <Section title="Correlation matrix" description={tip || "Point at a cell for its exact value."}>
        <Async q={q} rows={8}>{(d) => <div className="max-w-3xl"><Canvas square label="Correlation matrix heatmap" deps={[d]} draw={(c) => drawCorrelations(c, d, setTip)} /></div>}</Async>
      </Section>
    </Page>
  );
}
