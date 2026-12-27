# Frontend and backend separation

```text
backend/                 Flask: JSON API, market data, forecasting, database
frontend/                React UI
  src/styles/            Styling: design tokens and base styles
  src/components/ui/     shadcn/ui components
  src/pages/             One file or folder per route
app.py, *.py, web/       Import shims for existing scripts, tests and Gunicorn
templates/, static/      Previous Flask-served UI, kept until it is retired
```

React covers every page of the previous UI at the same addresses, plus
`/nifty`. It uses the existing JSON endpoints. The only new ones are
`/api/auth/session`, `/login`, `/register` and `/logout` (all under
`/api/auth/`), which share their password, lockout and two-factor logic with
the older form login.

## Run

- Development: `python app.py`, then `npm run dev` in `frontend/`.
  Open `http://localhost:5173`.
- Containers: `docker compose up --build`. React is on port 8080 and forwards
  API calls to Flask. Port 5000 still serves Flask directly.

See [frontend/README.md](../frontend/README.md) for the structure and
conventions.

## Retiring the previous UI

Do this as its own reviewed change:

1. Delete `templates/`, `static/` and the page routes that call
   `render_template`.
2. Remove or port the tests that read those files (accessibility, offline,
   touch, chart workspace and the Playwright smoke suite).
3. Drop the `static/js` syntax check from CI and stop publishing port 5000.
