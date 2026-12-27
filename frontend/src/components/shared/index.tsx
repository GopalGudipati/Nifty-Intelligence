/** Building blocks shared by every page. */
import type { UseQueryResult } from "@tanstack/react-query";
import { useEffect, useId, useState, type FormEvent, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import { Alert } from "@/components/ui/alert";
import { Button, type ButtonProps } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { NativeSelect } from "@/components/ui/native-select";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useApi, type Json } from "@/lib/api";
import { DASH, signed } from "@/lib/format";
import { cn } from "@/lib/utils";

/* ---------- layout ---------- */

export function Page({ title, description, actions, children }: { title: ReactNode; description?: ReactNode; actions?: ReactNode; children: ReactNode }) {
  useEffect(() => {
    if (typeof title === "string") document.title = `${title} · Stock Tracker`;
  }, [title]);
  return (
    <div className="flex min-w-0 flex-col gap-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div className="min-w-0">
          <h1 className="text-2xl font-semibold tracking-tight text-balance">{title}</h1>
          {description && <p className="mt-1 max-w-[72ch] text-muted-foreground">{description}</p>}
        </div>
        {actions && <Toolbar>{actions}</Toolbar>}
      </div>
      {children}
    </div>
  );
}

export function Section({ title, description, actions, children, className }: { title: ReactNode; description?: ReactNode; actions?: ReactNode; children?: ReactNode; className?: string }) {
  return (
    <Card className={className}>
      <CardHeader className="flex-row flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 space-y-1">
          <CardTitle>{title}</CardTitle>
          {description && <CardDescription className="max-w-[72ch]">{description}</CardDescription>}
        </div>
        {actions && <Toolbar className="no-print">{actions}</Toolbar>}
      </CardHeader>
      {children && <CardContent className="flex flex-col gap-4">{children}</CardContent>}
    </Card>
  );
}

export const Toolbar = ({ className, ...props }: React.ComponentProps<"div">) => (
  <div className={cn("flex flex-wrap items-center gap-2", className)} {...props} />
);

export const Muted = ({ className, ...props }: React.ComponentProps<"p">) => (
  <p className={cn("text-muted-foreground", className)} {...props} />
);

/* ---------- values ---------- */

/** Green for gains, red for losses. */
export function Change({ value, suffix = "%", children }: { value: number | null | undefined; suffix?: string; children?: ReactNode }) {
  if (value == null) return <>{DASH}</>;
  return <span className={value >= 0 ? "text-up" : "text-down"}>{children ?? signed(value, suffix)}</span>;
}

export const Signal = ({ value }: { value?: string | null }) => (
  <span className={value === "Bullish" ? "text-up" : value === "Bearish" ? "text-down" : ""}>{value ?? DASH}</span>
);

export const Sym = ({ s }: { s: string }) => (
  <Link to={`/stock/${encodeURIComponent(s)}`} className="font-medium underline-offset-4 hover:underline">{s}</Link>
);

export type StatItem = [label: ReactNode, value: ReactNode, note?: ReactNode] | false | null | undefined;

export function Stats({ items, className }: { items: StatItem[]; className?: string }) {
  return (
    <dl className={cn("grid grid-cols-2 overflow-hidden rounded-lg border bg-card sm:grid-cols-3 lg:grid-cols-[repeat(auto-fit,minmax(10rem,1fr))]", className)}>
      {items.filter((i): i is [ReactNode, ReactNode, ReactNode?] => !!i).map(([label, value, note], i) => (
        <div key={i} className="-mr-px -mb-px min-w-0 border-r border-b px-4 py-3">
          <dt className="text-xs text-muted-foreground">{label}</dt>
          <dd className="mt-1 font-semibold break-words tabular-nums">{value ?? DASH}</dd>
          {note && <dd className="mt-0.5 text-xs text-muted-foreground">{note}</dd>}
        </div>
      ))}
    </dl>
  );
}

/* ---------- data ---------- */

/** Loading, error and loaded states for one query. */
export function Async({ q, children, rows = 3, quiet }: { q: UseQueryResult<Json, Error>; children: (data: Json) => ReactNode; rows?: number; quiet?: boolean }) {
  if (q.data != null) return <>{children(q.data)}</>;
  if (q.isError) {
    return quiet
      ? <Muted>{q.error.message}</Muted>
      : (
        <Alert variant="destructive" className="flex flex-wrap items-center justify-between gap-3">
          <span>{q.error.message}</span>
          <Button size="sm" variant="outline" onClick={() => void q.refetch()}>Try again</Button>
        </Alert>
      );
  }
  return <Loading rows={rows} />;
}

function Loading({ rows }: { rows: number }) {
  const [slow, setSlow] = useState(false);
  useEffect(() => { const t = setTimeout(() => setSlow(true), 6000); return () => clearTimeout(t); }, []);
  return (
    <div role="status" aria-label="Loading" className="space-y-2">
      {slow && <Muted>Still working. Calculations across all stocks can take several minutes the first time, then load quickly.</Muted>}
      {Array.from({ length: rows }, (_, i) => <Skeleton key={i} className="h-8 w-full" />)}
    </div>
  );
}

export interface Column<T = Json> { head: ReactNode; cell: (row: T, index: number) => ReactNode; className?: string }

export function DataTable({ columns, rows, empty = "Nothing here yet.", pageSize = 50, rowKey }: { columns: Column[]; rows: Json[]; empty?: ReactNode; pageSize?: number; rowKey?: (row: Json, i: number) => React.Key }) {
  const [page, setPage] = useState(0);
  const pages = Math.max(1, Math.ceil(rows.length / pageSize));
  const current = Math.min(page, pages - 1);
  if (!rows.length) return <Muted>{empty}</Muted>;
  return (
    <div className="flex min-w-0 flex-col gap-3">
      <Table>
        <TableHeader>
          <TableRow className="hover:bg-transparent">{columns.map((c, i) => <TableHead key={i} className={c.className}>{c.head}</TableHead>)}</TableRow>
        </TableHeader>
        <TableBody>
          {rows.slice(current * pageSize, (current + 1) * pageSize).map((row, i) => (
            <TableRow key={rowKey ? rowKey(row, i) : row?.id ?? row?.symbol ?? i}>
              {columns.map((c, j) => <TableCell key={j} className={c.className}>{c.cell(row, current * pageSize + i)}</TableCell>)}
            </TableRow>
          ))}
        </TableBody>
      </Table>
      {pages > 1 && (
        <div className="no-print flex flex-wrap items-center justify-between gap-2 text-muted-foreground">
          <span>{current * pageSize + 1}–{Math.min(rows.length, (current + 1) * pageSize)} of {rows.length.toLocaleString()}</span>
          <div className="flex gap-2">
            <Button size="sm" variant="outline" disabled={current === 0} onClick={() => setPage(current - 1)}>Previous</Button>
            <Button size="sm" variant="outline" disabled={current >= pages - 1} onClick={() => setPage(current + 1)}>Next</Button>
          </div>
        </div>
      )}
    </div>
  );
}

/* ---------- forms and actions ---------- */

export const Field = ({ label, className, children }: { label: ReactNode; className?: string; children: ReactNode }) => (
  <label className={cn("flex min-w-0 flex-col gap-1.5 text-xs font-medium text-muted-foreground", className)}>
    <span>{label}</span>
    <span className="text-sm font-normal text-foreground">{children}</span>
  </label>
);

type InputProps = React.ComponentProps<typeof Input>;
export const TextField = ({ label, className, ...props }: InputProps & { label: ReactNode }) => (
  <Field label={label} className={className}><Input {...props} /></Field>
);
export const NumField = (props: InputProps & { label: ReactNode }) => <TextField type="number" step="any" {...props} />;

export type Option = string | number | [value: string | number, label: string];
type SelectProps = Omit<React.ComponentProps<"select">, "onChange"> & { options: Option[]; onValue?: (v: string) => void };

export const Select = ({ options, onValue, className, ...props }: SelectProps) => (
  <NativeSelect className={className} onChange={onValue ? (e) => onValue(e.target.value) : undefined} {...props}>
    {options.map((o) => {
      const [v, l] = Array.isArray(o) ? o : [o, String(o)];
      return <option key={v} value={v}>{l}</option>;
    })}
  </NativeSelect>
);
export const SelectField = ({ label, className, ...props }: SelectProps & { label: ReactNode }) => (
  <Field label={label} className={className}><Select {...props} /></Field>
);

export const MARKETS: Option[] = [["ALL", "All markets"], ["US", "United States"], ["IN", "India (NSE)"]];
export const HORIZONS: Option[] = [[1, "1 day"], [7, "7 days"], [30, "30 days"], [90, "90 days"]];

export const MarketSelect = ({ value, onValue }: { value: string; onValue: (v: string) => void }) => (
  <Select aria-label="Market" className="w-40" options={MARKETS} value={value} onValue={onValue} />
);

export function Check({ label, checked, onChange, name, defaultChecked }: { label: ReactNode; checked?: boolean; onChange?: (v: boolean) => void; name?: string; defaultChecked?: boolean }) {
  const id = useId();
  return (
    <span className="inline-flex h-9 items-center gap-2">
      <Checkbox id={id} name={name} checked={checked} defaultChecked={defaultChecked} onCheckedChange={(v) => onChange?.(v === true)} />
      <Label htmlFor={id} className="font-normal">{label}</Label>
    </span>
  );
}

/** Row of mutually exclusive buttons. */
export function Segmented({ options, value, onValue, label }: { options: Option[]; value: string; onValue: (v: string) => void; label: string }) {
  return (
    <div role="group" aria-label={label} className="inline-flex max-w-full overflow-x-auto rounded-md border p-0.5">
      {options.map((o) => {
        const [v, l] = Array.isArray(o) ? o : [o, String(o)];
        const on = String(v) === value;
        return (
          <button key={v} type="button" aria-pressed={on} onClick={() => onValue(String(v))}
            className={cn("h-7 shrink-0 rounded-sm px-2.5 text-xs whitespace-nowrap font-medium outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50", on ? "bg-secondary text-foreground" : "text-muted-foreground hover:text-foreground")}>
            {l}
          </button>
        );
      })}
    </div>
  );
}

const errorText = (e: unknown) => (e instanceof Error ? e.message : "Something went wrong.");

/** Runs an async action with a pending state; a returned string becomes a toast. */
export function Action({ run, confirm: question, children, variant = "outline", size = "default", ...props }: Omit<ButtonProps, "onClick"> & { run: () => Promise<string | void>; confirm?: string }) {
  const [busy, setBusy] = useState(false);
  return (
    <Button variant={variant} size={size} disabled={busy || props.disabled} aria-busy={busy} {...props}
      onClick={async () => {
        if (question && !window.confirm(question)) return;
        setBusy(true);
        try {
          const message = await run();
          if (message) toast.success(message);
        } catch (e) { toast.error(errorText(e)); } finally { setBusy(false); }
      }}>
      {busy ? "Working…" : children}
    </Button>
  );
}

export type FormValues = Record<string, string>;

/** Form whose fields are read by name on submit. */
export function ApiForm({ onSubmit, submit, children, className, reset, variant, extra, id }: {
  onSubmit: (values: FormValues, form: HTMLFormElement) => Promise<string | void>;
  submit: string; children: ReactNode; className?: string; reset?: boolean; variant?: ButtonProps["variant"]; extra?: ReactNode; id?: string;
}) {
  const [busy, setBusy] = useState(false);
  const handle = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const form = e.currentTarget;
    setBusy(true);
    try {
      const message = await onSubmit(formValues(form), form);
      if (message) toast.success(message);
      if (reset) form.reset();
    } catch (err) { toast.error(errorText(err)); } finally { setBusy(false); }
  };
  return (
    <form id={id} onSubmit={handle} className="flex flex-col gap-3">
      <div className={cn("grid grid-cols-2 items-end gap-3 sm:grid-cols-3 lg:grid-cols-[repeat(auto-fill,minmax(10rem,1fr))]", className)}>{children}</div>
      <Toolbar>
        <Button type="submit" variant={variant} disabled={busy} aria-busy={busy}>{busy ? "Working…" : submit}</Button>
        {extra}
      </Toolbar>
    </form>
  );
}

export const formValues = (form: HTMLFormElement): FormValues =>
  Object.fromEntries([...new FormData(form)].filter(([, v]) => typeof v === "string")) as FormValues;

/** Number from a form field, or undefined when blank. */
export const num = (v?: string) => {
  const n = parseFloat(v ?? "");
  return Number.isNaN(n) ? undefined : n;
};

/** Symbol input with autocomplete from the shared stock list. */
export function SymbolField({ label = "Symbol", ...props }: Omit<InputProps, "list"> & { label?: ReactNode }) {
  return <TextField label={label} name="symbol" list="all-symbols" autoCapitalize="characters" autoComplete="off" placeholder="AAPL" required {...props} />;
}

export function SymbolList() {
  const stocks = useApi("/api/stocks");
  const [ready, setReady] = useState(false);
  useEffect(() => { if (stocks.data) setReady(true); }, [stocks.data]);
  return (
    <datalist id="all-symbols">
      {ready && (stocks.data as Json[])?.map((s) => <option key={s.symbol} value={s.symbol}>{s.name}</option>)}
    </datalist>
  );
}

export const DownloadLink = ({ href, children }: { href: string; children: ReactNode }) => (
  <Button asChild variant="outline"><a href={href} download>{children}</a></Button>
);
