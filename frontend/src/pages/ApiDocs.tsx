import { useState } from "react";
import { Link } from "react-router-dom";
import { Async, DataTable, Page, Section } from "@/components/shared";
import { Input } from "@/components/ui/input";
import { useApi, type Json } from "@/lib/api";
import { plural } from "@/lib/format";

export default function ApiDocs() {
  const [filter, setFilter] = useState("");
  const q = useApi("/api/docs.json");
  const rows: Json[] = (q.data ?? []).filter((e: Json) => `${e.group} ${e.method} ${e.path} ${e.description}`.toLowerCase().includes(filter.toLowerCase()));
  const groups = [...new Set(rows.map((e) => e.group))];
  return (
    <Page title="API docs" description={<>Every endpoint needs a login or an <code>X-API-Key</code> header. Create keys on the <Link className="underline underline-offset-4" to="/account">Account page</Link>.</>}>
      <Section title="Using an API key" description="Keys are shown once and stored only as a hash. Each has a daily limit; past it the API answers 429 with a Retry-After header.">
        <pre className="overflow-x-auto rounded-md bg-muted p-4 text-xs"><code>{`curl -H "X-API-Key: stk_..." http://localhost:5000/api/v1/health\n\n# Rotate: the old key stops working immediately\ncurl -X POST -H "X-API-Key: stk_..." http://localhost:5000/api/account/api-keys/1/rotate`}</code></pre>
      </Section>
      <div className="flex items-center gap-3"><Input type="search" aria-label="Filter endpoints" placeholder="Filter endpoints" className="max-w-xs" value={filter} onChange={(e) => setFilter(e.target.value)} /><span className="text-muted-foreground">{plural(rows.length, "endpoint")}</span></div>
      <Async q={q}>{() => groups.map((g) => (
        <Section key={g} title={g}><DataTable pageSize={200} rows={rows.filter((e) => e.group === g)} rowKey={(e) => e.method + e.path} columns={[{ head: "Method", cell: (e) => e.method }, { head: "Path", cell: (e) => <code>{e.path}</code> }, { head: "Description", cell: (e) => e.description, className: "min-w-72 whitespace-normal" }]} /></Section>
      ))}</Async>
    </Page>
  );
}
