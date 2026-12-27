import {
  Activity, Bell, BellRing, BookOpen, CalendarDays, CandlestickChart, Code2, Coins, Database, FileText, Filter, GitCompare, Grid3x3,
  Landmark, LayoutGrid, LineChart, PiggyBank, Settings, Target, Trophy, User, Wallet, type LucideIcon,
} from "lucide-react";

export interface NavItem { to: string; label: string; icon: LucideIcon; badge?: "alerts" | "notifications" }

export const NAV: { group: string; items: NavItem[] }[] = [
  { group: "Markets", items: [
    { to: "/", label: "Market", icon: Activity },
    { to: "/nifty", label: "NIFTY 50", icon: Landmark },
    { to: "/predictions", label: "Predictions", icon: LineChart },
    { to: "/screener", label: "Screener", icon: Filter },
    { to: "/leaderboards", label: "Leaderboards", icon: Trophy },
    { to: "/compare", label: "Compare", icon: GitCompare },
    { to: "/correlations", label: "Correlations", icon: Grid3x3 },
    { to: "/layouts", label: "Chart layouts", icon: LayoutGrid },
    { to: "/indices/options", label: "Index options", icon: CandlestickChart },
  ] },
  { group: "My money", items: [
    { to: "/portfolio", label: "Portfolio", icon: Wallet },
    { to: "/alerts", label: "Alerts", icon: BellRing, badge: "alerts" },
    { to: "/notifications", label: "Notifications", icon: Bell, badge: "notifications" },
    { to: "/planner", label: "Planner", icon: PiggyBank },
  ] },
  { group: "Reports", items: [
    { to: "/digest", label: "Weekly digest", icon: FileText },
    { to: "/earnings-calendar", label: "Earnings", icon: CalendarDays },
    { to: "/dividends", label: "Dividends", icon: Coins },
    { to: "/accuracy", label: "Accuracy", icon: Target },
    { to: "/data-quality", label: "Data quality", icon: Database },
  ] },
  { group: "More", items: [
    { to: "/learn", label: "Learn", icon: BookOpen },
    { to: "/account", label: "Account", icon: User },
    { to: "/settings", label: "Settings", icon: Settings },
    { to: "/api-docs", label: "API docs", icon: Code2 },
  ] },
];
