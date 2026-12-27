import { useState } from "react";
import { Link } from "react-router-dom";
import { Action, Async, Check, DataTable, Page, Section } from "@/components/shared";
import { Badge } from "@/components/ui/badge";
import { api, refresh, useApi } from "@/lib/api";
import { dateTime } from "@/lib/format";

const read = async (id: number) => { await api.post(`/api/notifications/${id}/read`); await refresh("/api/notifications"); };

export default function Notifications() {
  const [unread, setUnread] = useState(false);
  const q = useApi(`/api/notifications?limit=100${unread ? "&unread=1" : ""}`, { every: 15_000, keep: true });
  return (
    <Page title="Notifications" actions={<>
      <Check label="Unread only" checked={unread} onChange={setUnread} />
      <Action run={async () => { await api.post("/api/notifications/read-all"); await refresh("/api/notifications"); }}>Mark all read</Action>
    </>}>
      <Section title="Inbox" description={q.data && `${q.data.unread_count} unread, ${q.data.total} in total`}>
        <Async q={q}>{(d) => <DataTable rows={d.notifications} empty="No notifications." columns={[
          { head: "When", cell: (n) => dateTime(n.created_at) }, { head: "Type", cell: (n) => n.kind },
          { head: "Message", className: "min-w-64 whitespace-normal", cell: (n) => <>{n.link?.startsWith("/") ? <Link className="font-medium underline-offset-4 hover:underline" to={n.link} onClick={() => void read(n.id)}>{n.title}</Link> : <span className="font-medium">{n.title}</span>}<div className="text-muted-foreground">{n.body}</div></> },
          { head: "Status", cell: (n) => n.read_at ? <Badge variant="outline">Read</Badge> : <Action size="sm" run={() => read(n.id)}>Mark read</Action> },
        ]} />}</Async>
      </Section>
    </Page>
  );
}
