import { useState } from "react";
import { ApiForm, Async, Change, DataTable, Page, Section, SelectField, Sym, TextField } from "@/components/shared";
import { Canvas } from "@/components/shared/canvas";
import { qs, useApi } from "@/lib/api";
import { drawCompare } from "@/lib/charts/panels";

export default function Compare() {
  const [form, setForm] = useState({ symbols: "AAPL,MSFT,TCS,RELIANCE", range: "6M" });
  const q = useApi(`/api/compare?${qs(form)}`);
  return (
    <Page title="Compare" description="Up to six symbols, each starting at 100.">
      <Section title="Relative performance">
        <ApiForm submit="Compare" className="sm:grid-cols-[1fr_8rem] lg:grid-cols-[24rem_8rem]" onSubmit={async (v) => setForm({ symbols: v.symbols.toUpperCase(), range: v.range })}>
          <TextField label="Symbols, separated by commas" name="symbols" defaultValue={form.symbols} required />
          <SelectField label="Range" name="range" options={["1W", "1M", "6M", "1Y", "5Y"]} defaultValue={form.range} />
        </ApiForm>
        <Async q={q} rows={8}>{(d) => <>
          <Canvas label="Normalized price comparison" height={360} deps={[d]} draw={(c) => drawCompare(c, d)} />
          <DataTable rows={d.symbols} rowKey={(s) => s} columns={[{ head: "Symbol", cell: (s) => <Sym s={s} /> }, { head: "Return over period", cell: (s) => <Change value={d.returns[s]} /> }]} />
        </>}</Async>
      </Section>
    </Page>
  );
}
