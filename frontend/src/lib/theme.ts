import { useSyncExternalStore } from "react";

const listeners = new Set<() => void>();
const isDark = () => document.documentElement.classList.contains("dark");

export function setTheme(theme: "dark" | "light") {
  document.documentElement.classList.toggle("dark", theme === "dark");
  try { localStorage.setItem("theme", theme); } catch { /* storage unavailable */ }
  listeners.forEach((l) => l());
}
export const toggleTheme = () => setTheme(isDark() ? "light" : "dark");

export function useTheme(): "dark" | "light" {
  return useSyncExternalStore((l) => { listeners.add(l); return () => listeners.delete(l); }, () => (isDark() ? "dark" : "light"));
}
