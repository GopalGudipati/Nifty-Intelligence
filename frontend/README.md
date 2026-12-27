# Frontend

React 19, TypeScript, Vite, Tailwind CSS 4 and shadcn/ui. It talks to the Flask
backend only through JSON endpoints.

## Run

```bash
# Terminal 1, repository root
python app.py

# Terminal 2
cd frontend
npm install
npm run dev        # http://localhost:5173
```

Vite forwards `/api`, `/oauth` and `/share` to `http://127.0.0.1:5000`. Set
`VITE_BACKEND_URL` to use another address. With live data the
backend downloads prices before it answers, so the first start takes several
minutes; set `STOCK_MARKET_MODE=simulated` for an instant start. `npm run build` type-checks and
writes the production build to `dist/`.

## Structure

```text
src/
  styles/globals.css     All design tokens (colours, radius, fonts) and base styles
  components/ui/         shadcn/ui components
  components/shared/     Page, table, form and loading building blocks
  components/charts/     Price chart and backtest views
  components/layout/     Sidebar, header, live updates, shortcuts
  lib/api.ts             The only module that calls Flask (session, CSRF, caching)
  lib/charts/            Canvas drawing and indicator maths, no React
  pages/                 One file or folder per route
```

- Change the look in `styles/globals.css`; components use tokens, not fixed colours.
- Add shadcn components with `npx shadcn@latest add <name>`.
- Read data with `useApi(path)`; after a change call `refresh(pathPrefix)`.

## Notes

- For Upstox and external login, register the callback on the address people
  open, for example `http://localhost:5173/api/brokers/upstox/callback`.
- Offline support and push notifications work in the production build only.
- Behind the nginx container Flask sees one client address, so its per-client
  rate limit is shared by everyone. Raise `STOCK_RATE_LIMIT_PER_MIN` for a
  multi-user installation.
