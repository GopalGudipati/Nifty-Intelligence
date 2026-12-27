import { useParams } from "react-router-dom";
import { Async, Page, Section } from "@/components/shared";
import { useApi } from "@/lib/api";
import { dateTime } from "@/lib/format";

export default function Shared() {
  const { token } = useParams();
  const q = useApi(`/share/${encodeURIComponent(token!)}`);
  return (
    <Page title="Shared snapshot">
      <Async q={q}>{(d) => <Section title={d.kind} description={`Read only. Expires ${dateTime(d.expires_at)}.`}><pre className="overflow-x-auto rounded-md bg-muted p-4 text-xs">{JSON.stringify(d.payload, null, 2)}</pre></Section>}</Async>
    </Page>
  );
}
