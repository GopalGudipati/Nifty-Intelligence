import { lazy } from "react";
import { createBrowserRouter, Link, Navigate, Outlet, RouterProvider, useLocation, useRouteError } from "react-router-dom";
import { AppShell } from "@/components/layout/AppShell";
import { Page } from "@/components/shared";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { useSession } from "@/lib/auth";
import { AuthPage } from "@/pages/Auth";

const pages = {
  "/": lazy(() => import("@/pages/Market")),
  "/nifty": lazy(() => import("@/pages/Nifty")),
  "/stock/:symbol": lazy(() => import("@/pages/stock/Stock")),
  "/predictions": lazy(() => import("@/pages/Predictions")),
  "/screener": lazy(() => import("@/pages/Screener")),
  "/leaderboards": lazy(() => import("@/pages/Leaderboards")),
  "/compare": lazy(() => import("@/pages/Compare")),
  "/correlations": lazy(() => import("@/pages/Correlations")),
  "/layouts": lazy(() => import("@/pages/Layouts")),
  "/indices/options": lazy(() => import("@/pages/IndexOptions")),
  "/portfolio": lazy(() => import("@/pages/portfolio/Portfolio")),
  "/alerts": lazy(() => import("@/pages/Alerts")),
  "/notifications": lazy(() => import("@/pages/Notifications")),
  "/planner": lazy(() => import("@/pages/Planner")),
  "/digest": lazy(() => import("@/pages/Digest")),
  "/earnings-calendar": lazy(() => import("@/pages/EarningsCalendar")),
  "/dividends": lazy(() => import("@/pages/Dividends")),
  "/accuracy": lazy(() => import("@/pages/Accuracy")),
  "/data-quality": lazy(() => import("@/pages/DataQuality")),
  "/learn": lazy(() => import("@/pages/Learn")),
  "/account": lazy(() => import("@/pages/Account")),
  "/settings": lazy(() => import("@/pages/Settings")),
  "/api-docs": lazy(() => import("@/pages/ApiDocs")),
  "/shared/:token": lazy(() => import("@/pages/Shared")),
};

/** Sends signed-out visitors to the login page and brings them back after. */
function RequireSession() {
  const { data, error, refetch } = useSession();
  const { pathname, search } = useLocation();
  if (error) {
    return (
      <div className="mx-auto mt-24 max-w-md space-y-4 px-4">
        <Alert variant="destructive">{error.message}</Alert>
        <Button variant="outline" onClick={() => void refetch()}>Try again</Button>
      </div>
    );
  }
  if (!data) return null;
  if (!data.authenticated) return <Navigate to={`/login?next=${encodeURIComponent(pathname + search)}`} replace />;
  return <Outlet />;
}

function RouteError() {
  const error = useRouteError();
  return (
    <div className="mx-auto mt-24 max-w-md space-y-4 px-4">
      <Alert variant="destructive">This page could not be shown: {error instanceof Error ? error.message : "unknown error"}</Alert>
      <Button variant="outline" onClick={() => window.location.reload()}>Reload</Button>
    </div>
  );
}

const NotFound = () => (
  <Page title="Page not found" description="That address does not match any page."><Button asChild className="w-fit"><Link to="/">Go to Market</Link></Button></Page>
);

const router = createBrowserRouter([
  { path: "/login", element: <AuthPage mode="login" />, errorElement: <RouteError /> },
  { path: "/register", element: <AuthPage mode="register" />, errorElement: <RouteError /> },
  {
    element: <RequireSession />,
    errorElement: <RouteError />,
    children: [{
      element: <AppShell />,
      children: [
        ...Object.entries(pages).map(([path, Component]) => ({ path, element: <Component />, errorElement: <RouteError /> })),
        { path: "*", element: <NotFound /> },
      ],
    }],
  },
]);

export default function App() {
  return <RouterProvider router={router} />;
}
