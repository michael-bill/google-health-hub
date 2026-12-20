# Google Health Hub web client

React, strict TypeScript and Vite. The development page checks the local
server through `GET /healthz`. It only reports process availability. It has
no sign-in, health records or Google credentials.

## Run locally

Install the [Python project](../CONTRIBUTING.md) first. In a shell without
Google or Hub environment variables, start the HTTP server from the repository
root with a temporary database. This example skips the private project .env.

```sh
workdir=$(mktemp -d)
SQLITE_PATH="$workdir/test.sqlite3" EXPORT_DIR="$workdir/exports" \
  google-health-hub --env-file /dev/null serve
```

In a second terminal, use Node.js 24 and npm from the repository root.

```sh
cd frontend
npm ci --ignore-scripts
npm run dev
```

Open [the local client](http://127.0.0.1:5173/app/). Vite proxies only the
liveness check to `127.0.0.1:8767`. Keep secrets out of the frontend environment
and bundle. Run `npm run build` to type-check and build `dist/`.

## Planned dashboard

The production server does not serve this development page. The intended
layout is a same-origin app under `/app/` with session-protected JSON routes
under `/api/v1/`. The server will resolve the signed-in user and call
`HealthService`. Google credentials stay on the server. Existing MCP clients
keep using `/mcp`, and the owner manages invitations at `/admin`.
