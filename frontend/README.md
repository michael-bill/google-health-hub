# Google Health Hub dashboard

React, strict TypeScript, Vite, TanStack Query and Apache ECharts. Production
serves the bundle from the same HTTPS origin as the Python server. The
dashboard reads `GET /api/v1/summary?date=YYYY-MM-DD&days=7` using an HttpOnly
session cookie. The date is inclusive. Supported periods are 7, 14 and 30 days.

## Develop locally

Use Node.js 24 and npm from the repository root.

```sh
cd frontend
npm ci --ignore-scripts
npm run dev
```

[The Vite development page](http://127.0.0.1:5173/app/) uses synthetic data
and does not contact Google. Run `npm run build` to type-check and create
`dist/`. The demo is excluded from production. Run `npm run format` to format
the source.

## Run with Google

The Docker build includes the dashboard. For a Python installation, point
`HEALTH_WEB_DIR` to the absolute path of the built `frontend/dist` directory.
See [Deployment](../deploy/README.md). Open an invitation from the server owner to
connect Google directly or use `/app/` for an already linked account.
The independent MCP setup guide is at `/connect`. Keep secrets out of the frontend environment
and bundle. The dashboard never accepts MCP tokens, upstream credentials
or user IDs from the browser.
