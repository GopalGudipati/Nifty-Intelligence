import { useQuery } from "@tanstack/react-query";
import { api, ApiError, queryClient, SESSION_KEY, type Session } from "./api";

const OFFLINE_USER = "offlineUser";

/** Offline, show saved pages to whoever was signed in on this device last. */
async function readSession(): Promise<Session> {
  try {
    const session: Session = await api.get(SESSION_KEY[0]);
    remember(session);
    return session;
  } catch (error) {
    const saved = localStorage.getItem(OFFLINE_USER);
    if (error instanceof ApiError && error.status === 0 && !navigator.onLine && saved) return { authenticated: true, user: JSON.parse(saved), csrf_token: "", oauth_providers: [] };
    throw error;
  }
}

function remember(session: Session) {
  if (session.user) localStorage.setItem(OFFLINE_USER, JSON.stringify(session.user));
  else localStorage.removeItem(OFFLINE_USER);
}

window.addEventListener("online", () => void queryClient.invalidateQueries());

export const useSession = () =>
  useQuery<Session, Error>({ queryKey: SESSION_KEY, queryFn: readSession, staleTime: Infinity, refetchInterval: (q) => (q.state.status === "error" ? 5000 : false) });

/** Drop the previous user's cached data whenever the session changes. */
export function setSession(session: Session) {
  remember(session);
  queryClient.removeQueries({ predicate: (q) => q.queryKey[0] !== SESSION_KEY[0] });
  queryClient.setQueryData(SESSION_KEY, session);
  // Offline copies belong to the previous user too (see public/sw.js).
  if ("caches" in window) void caches.delete("stock-tracker-ui-data");
}

export const login = async (body: { username: string; password: string; totp?: string }) => setSession(await api.post("/api/auth/login", body));
export const register = async (body: { username: string; password: string }) => setSession(await api.post("/api/auth/register", body));
export const logout = async () => setSession(await api.post("/api/auth/logout"));
/** Re-read the session after the server ended it (restore, account deletion). */
export const reloadSession = async () => setSession(await api.get(SESSION_KEY[0]));
