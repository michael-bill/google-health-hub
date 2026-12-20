# Contributing to Google Health Hub

Install with `python -m pip install -e '.[test]'` in a Python 3.11+ virtual
environment from the repository root. Run these checks before committing.

```sh
ruff check backend tests scripts
ruff format --check backend tests scripts
pytest -q
```

For the browser client, see [frontend/README.md](frontend/README.md). Node.js
is only needed for frontend development. The public site in `docs/` is published
separately by GitHub Pages and must stay free of accounts and health data.

## Server layout

All paths below are relative to [backend/health_hub](backend/health_hub/).

| Path | Responsibility |
| --- | --- |
| `core/` | HealthService, Google client, catalog, queries, cache, storage and exports |
| `runtime.py` | One set of shared clients and services per process |
| `app.py` | Starlette entry point, HTTP routes, host checks and shutdown |
| `mcp/` | Tool contracts, stdio and HTTP caller identity, telemetry, bearer access and downloads |
| `auth/` | OAuth provider, account binding, grants and token vault |
| `web/` | Existing server-rendered RU/EN connection, consent and owner pages |
| `config.py`, `cli.py` | Configuration, startup and operator commands |

Keep the core independent of the MCP SDK and Starlette. A browser handler
should use the same `runtime.service` as an MCP tool. Resolve the caller from
a verified session on the server and check Google identity before reading
health data, including cached values. Browser sessions will need their own
access checks. The admin cookie only grants access to the owner dashboard.

Preserve units, sources and pagination cursors. Keep missing values distinct
from zero. Cover cross-user isolation and partial responses with synthetic
tests. Live checks belong in the opt-in `scripts/` directory. Never log
credential-bearing exceptions or commit private .env files, SQLite databases
or real account fixtures. Update the privacy documentation when data storage
or sharing changes.

Use a short meaningful commit title without a body.
