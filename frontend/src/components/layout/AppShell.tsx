import { LogOut, Menu, Moon, Search, Sun } from "lucide-react";
import { Suspense, useEffect, useRef, useState } from "react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { Action, SymbolList } from "@/components/shared";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { useApi, type Json } from "@/lib/api";
import { logout, useSession } from "@/lib/auth";
import { toggleTheme, useTheme } from "@/lib/theme";
import { cn } from "@/lib/utils";
import { NAV } from "./nav";
import { useBadges, useShortcuts, useStream } from "./use-live";

type Badges = { alerts: number; notifications: number };

const Brand = () => (
  <NavLink to="/" className="flex items-center gap-2 px-2 text-base font-semibold">
    <img src="/icon.svg" alt="" className="size-6 rounded" /> Stock Tracker
  </NavLink>
);

function Nav({ badges }: { badges: Badges }) {
  return (
    <nav aria-label="Primary" className="flex flex-col gap-5">
      {NAV.map(({ group, items }) => (
        <div key={group}>
          <p className="mb-1 px-2 text-xs font-medium text-muted-foreground">{group}</p>
          {items.map(({ to, label, icon: Icon, badge }) => (
            <NavLink key={to} to={to} end={to === "/"}
              className={({ isActive }) => cn("flex h-8 items-center gap-2.5 rounded-md px-2 text-sm outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50",
                isActive ? "bg-accent font-medium" : "text-muted-foreground hover:bg-accent/60 hover:text-foreground")}>
              <Icon className="size-4 shrink-0" aria-hidden /> {label}
              {badge && badges[badge] > 0 && <span className="ml-auto rounded bg-primary px-1.5 text-xs font-medium text-primary-foreground tabular-nums">{badges[badge]}</span>}
            </NavLink>
          ))}
        </div>
      ))}
    </nav>
  );
}

function SymbolSearch({ inputRef }: { inputRef: React.RefObject<HTMLInputElement | null> }) {
  const navigate = useNavigate();
  const stocks = useApi("/api/stocks");
  return (
    <form role="search" className="relative min-w-0 flex-1 sm:max-w-xs"
      onSubmit={(e) => {
        e.preventDefault();
        const input = inputRef.current!;
        const value = input.value.trim().toUpperCase();
        if (!value) return;
        const known = (stocks.data as Json[] | undefined)?.some((s) => s.symbol === value);
        navigate(known ? `/stock/${encodeURIComponent(value)}` : `/?q=${encodeURIComponent(value)}`);
        input.value = "";
        input.blur();
      }}>
      <Search aria-hidden className="absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground" />
      <Input ref={inputRef} type="search" list="all-symbols" autoComplete="off" aria-label="Search symbol" placeholder="Search symbol" className="pl-9" />
    </form>
  );
}

export function AppShell() {
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const { data: session } = useSession();
  const theme = useTheme();
  const status = useStream(navigate);
  const badges = useBadges(navigate);
  const [menu, setMenu] = useState(false);
  const [help, setHelp] = useState(false);
  const search = useRef<HTMLInputElement>(null);
  useShortcuts({ navigate, search: () => search.current?.focus(), theme: toggleTheme, help: () => setHelp(true) });
  useEffect(() => { setMenu(false); window.scrollTo(0, 0); }, [pathname]);

  return (
    <div className="min-h-dvh lg:pl-56">
      <a href="#main" className="sr-only z-50 rounded-md bg-primary px-3 py-2 text-primary-foreground focus:not-sr-only focus:fixed focus:top-2 focus:left-2">Skip to content</a>
      <aside className="no-print fixed inset-y-0 left-0 hidden w-56 flex-col gap-5 overflow-y-auto border-r px-3 py-4 lg:flex">
        <Brand />
        <Nav badges={badges} />
      </aside>
      <header className="no-print sticky top-0 z-40 flex h-14 items-center gap-2 border-b bg-background px-4 lg:px-6">
        <Button variant="ghost" size="icon" className="lg:hidden" aria-label="Open menu" onClick={() => setMenu(true)}><Menu /></Button>
        <SymbolSearch inputRef={search} />
        <div className="ml-auto flex items-center gap-1">
          <Button variant="ghost" size="icon" aria-label={theme === "dark" ? "Use light theme" : "Use dark theme"} onClick={toggleTheme}>{theme === "dark" ? <Sun /> : <Moon />}</Button>
          {session?.user && <>
            <span className="hidden px-2 text-muted-foreground sm:inline">{session.user.username}</span>
            <Action variant="ghost" size="icon" aria-label="Log out" title="Log out" run={logout}><LogOut /></Action>
          </>}
        </div>
      </header>
      <Dialog open={menu} onOpenChange={setMenu}>
        <DialogContent side="left" aria-describedby={undefined}>
          <DialogTitle><Brand /></DialogTitle>
          <Nav badges={badges} />
        </DialogContent>
      </Dialog>
      <Dialog open={help} onOpenChange={setHelp}>
        <DialogContent>
          <DialogTitle>Keyboard shortcuts</DialogTitle>
          <DialogDescription>Shortcuts are ignored while you are typing.</DialogDescription>
          <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-2">
            {[["/", "Search a symbol"], ["g then h, p, s, a, n, d, c", "Market, predictions, screener, alerts, notifications, digest, correlations"], ["t", "Switch theme"], ["?", "Show this help"]].map(([k, v]) => (
              <div key={k} className="contents"><dt className="font-medium">{k}</dt><dd className="text-muted-foreground">{v}</dd></div>
            ))}
          </dl>
        </DialogContent>
      </Dialog>
      <main id="main" tabIndex={-1} className="mx-auto w-full max-w-7xl px-4 py-6 outline-none lg:px-6">
        {status && <Alert variant="warning" className="mb-4">{status}</Alert>}
        <Suspense fallback={<Skeleton className="h-64 w-full" />}><Outlet /></Suspense>
      </main>
      <footer className="mx-auto max-w-7xl px-4 pb-8 text-xs text-muted-foreground lg:px-6">
        US and India prices via Yahoo Finance (delayed) when available, simulated otherwise. Not investment advice.
      </footer>
      <SymbolList />
    </div>
  );
}
