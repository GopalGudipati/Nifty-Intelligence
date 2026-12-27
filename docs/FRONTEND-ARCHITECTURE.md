# Frontend and backend separation

```text
backend/                 Flask: JSON API, market data, forecasting, database
frontend/                React UI
  src/styles/            Styling: design tokens and base styles
  src/components/ui/     shadcn/ui components
  src/pages/             One file or folder per route
app.py, *.py, web/       Import shims for existing scripts, tests and Gunicorn
```

Flask serves JSON only; it has no templates or static files. React owns every
page address and signs in through `/api/auth/session`, `/login`, `/register`
and `/logout` (all under `/api/auth/`).

## Run

- Development: `python app.py`, then `npm run dev` in `frontend/`.
  Open `http://localhost:5173`.
- Containers: `docker compose up --build`. React is on port 8080 and forwards
  API calls to Flask. Port 5000 exposes the API directly.

See [frontend/README.md](../frontend/README.md) for the structure and
conventions.
