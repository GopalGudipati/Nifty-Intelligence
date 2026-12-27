import { useState } from "react";
import { ApiForm, Async, NumField, Page, Section, Stats } from "@/components/shared";
import { Canvas } from "@/components/shared/canvas";
import { qs, useApi } from "@/lib/api";
import { drawGrowth } from "@/lib/charts/panels";
import { number } from "@/lib/format";

const COMMON = { years: "10", annual_return_pct: "12", initial: "0", step_up_pct: "0" };
const whole = (n: number) => number(n, 0);

const Shared = () => <>
  <NumField label="Years" name="years" min={0.5} max={40} defaultValue={10} required /><NumField label="Return % per year" name="annual_return_pct" min={-20} max={50} defaultValue={12} required />
  <NumField label="Starting amount" name="initial" min={0} defaultValue={0} /><NumField label="Yearly increase %" name="step_up_pct" min={-10} max={50} defaultValue={0} />
</>;

export default function Planner() {
  const [sip, setSip] = useState<Record<string, string>>({ monthly: "500", ...COMMON });
  const [goal, setGoal] = useState<Record<string, string> | null>(null);
  const sipQ = useApi(`/api/planner/sip?${qs(sip)}`, { keep: true });
  const goalQ = useApi(goal && `/api/planner/goal?${qs(goal)}`, { keep: true });
  return (
    <Page title="Planner" description="Illustrative projections at a constant return. Real markets do not move in straight lines.">
      <Section title="Monthly investment (SIP)">
        <ApiForm submit="Project" onSubmit={async (v) => setSip(v)}><NumField label="Monthly amount" name="monthly" min={0} defaultValue={500} required /><Shared /></ApiForm>
        <Async q={sipQ}>{(d) => <>
          <Stats items={[["Future value", whole(d.future_value)], ["Total invested", whole(d.total_invested)], ["Growth", whole(d.growth)]]} />
          <Canvas label="Growth projection" deps={[d]} draw={(c) => drawGrowth(c, d.yearly)} />
        </>}</Async>
      </Section>
      <Section title="Goal" description="How much to invest each month to reach a target.">
        <ApiForm submit="Work out monthly amount" onSubmit={async (v) => setGoal(v)}><NumField label="Target" name="target" min={0} defaultValue={100000} required /><Shared /><NumField label="Inflation % per year" name="inflation_pct" min={-5} max={20} defaultValue={0} /></ApiForm>
        {goal && <Async q={goalQ}>{(d) => <Stats items={[["Monthly amount needed", whole(d.required_monthly)], ["Target in today's money", whole(d.target)], !!d.nominal_target && Math.abs(d.nominal_target - d.target) > 0.5 && ["Target after inflation", whole(d.nominal_target)], ["Projected", whole(d.future_value)], ["Total invested", whole(d.total_invested)]]} />}</Async>}
      </Section>
    </Page>
  );
}
