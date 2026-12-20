# Google Health Hub

A self-hosted project for accessing Fitbit history through the
[Google Health API](https://developers.google.com/health/data-types).
Connect an MCP client to read measurements, explore trends and optionally
log entries. Each user authorizes their own Google account.

The Python server supports Streamable HTTP and local stdio. The
[web client](frontend/) displays activity, sleep, heart metrics, body
measurements, logged nutrition and workouts. The separate owner dashboard
manages invitations and server usage.

| Goal | Start here |
| --- | --- |
| Join an existing server | [Use an invitation](#use-an-invitation) |
| Connect an AI assistant | [MCP setup](#connect-a-client) |
| Host a server and invite people | [Deployment](deploy/README.md) · [Owner dashboard](#owner-dashboard) |
| Run a local, read-only instance | [Local setup](#install-and-run-locally-forwarded-mode) |
| View my measurements | [Personal dashboard](#personal-dashboard) |
| Develop the web client | [Local setup and build](frontend/README.md) |
| Review permissions and storage | [Security](SECURITY.md) · [Privacy](docs/privacy.html) |

## Upgrading from Google Health MCP

The repository is now `michael-bill/google-health-hub`. Existing MCP connections,
OAuth callbacks, deployment paths and databases are unchanged. The Python
distribution keeps its `google-health-mcp` name for in-place upgrades.
Both `google-health-mcp` and `python -m health_mcp` still work. For an existing
editable checkout, reinstall after pulling the new package layout.

```sh
python -m pip install -e '.[test]'
```

## Use an invitation

Open the private link from the server owner. If you have only the code,
choose **I have a code** on the server home page. Choose either way to join.

- **Personal dashboard** — sign in with the Google account linked to Fitbit.
  Allow reading activity, health metrics, sleep, nutrition and profile. You
  land in the dashboard with no MCP client required.
- **AI assistant** — select **Set up MCP**. Follow the client instructions below.

The first successful connection binds the account. You can then use the other
interface with the same account. Each MCP client still requires its own consent.
Never share the invitation URL or code with an assistant.

## Connect a client

1. **Open the setup guide**. For a first connection use **Set up MCP** on
   your invitation. Returning users can open `/connect` directly.
2. **Add the server**. In ChatGPT or another MCP client, paste the server URL
   ending in `/mcp`, select OAuth and leave the advanced settings at their defaults.
   In Codex or Claude Code, you can instead paste the prepared message from
   the invitation page. Keep the invitation link and one-time code private.
3. **Choose permissions**. Check the client name and return address. Reading
   is required. **Add entries** and **Delete entries** are independent and off by
   default. Select **Continue with Google**, sign in with the account linked
   to Fitbit and approve the categories you want to use.
4. **Verify the connection** with `get_data_status`. Check `writable_data_types`
   for additions and `deletable_data_types` for deletions. Reconnect in the
   same client to change your choices.

The page follows your browser's language. Select RU or EN to switch.
If sign-in opens in another browser, use **Enter an invitation code** for
the first connection. Returning users can leave it empty.

For example, add this entry to `mcpServers` in Cursor's `~/.cursor/mcp.json`
(replace the example URL, preserve any other entries):

```json
{
  "mcpServers": {
    "google_health": { "url": "https://health.example.com/mcp" }
  }
}
```

For Codex, use the [example config](examples/codex-oauth.toml) or run:

```sh
codex mcp add google_health --url https://health.example.com/mcp --oauth-client-registration dcr
```

Google uses the same write permissions for adding and deleting. The server
enforces each choice separately, per connection. Declining a Google write
category disables both actions for that category. MCP clients can list tools
even when the session lacks permission to use them. Forwarded and local
stdio connections only support reading.

## Logging

Ask for a specific entry, for example “Log 350 ml of water at 13:15 today,
UTC+3” or “Record my weight of 74.2 kg at 08:00, UTC+3.” A food estimate
should be confirmed before logging. Check for existing workouts or sleep first.

| Tool | Required input | Google record |
| --- | --- | --- |
| `log_weight` | `at`, `kg` | weight |
| `log_body_fat` | `at`, `percent` (18.2 means 18.2%) | body-fat |
| `log_water` | `at`, `milliliters` for one drink | hydration-log |
| `log_meal` | `at`, `food`, `meal_type`, `kcal`, `protein_g`, `fat_g`, `carbs_g` for the whole portion | nutrition-log |
| `log_workout` | `start`, `end`, `exercise_type` (e.g. RUNNING), optional distance in meters and kcal | exercise |
| `log_sleep` | `start`, `end` without estimated sleep stages | sleep |

Use ISO timestamps with offsets, e.g. `2026-03-16T08:15:00+03:00`.
Meals accept BREAKFAST, LUNCH, DINNER or SNACK. Water and meal events use
one-second intervals. Save the returned `data_type` and `record_id` for corrections.

A confirmed write returns `created` and a Google record ID. Identical normalized
requests by the same user within 24 hours return `already_created` or, for
unconfirmed operations, `WRITE_UNCONFIRMED_CHECK_GOOGLE`. Check the account
before trying again. A different timestamp or payload is a different request.
The server never automatically retries a create. Writes invalidate that user's
response cache. Google may still take time to surface new data.

### Correct an entry

1. Call `preview_delete` with the exact `data_type` and `record_id` from a
   successful `log_*` call. Show the user the current values and time.
2. Wait for explicit confirmation. Call `delete_record` in the same client
   with those two fields, the returned `review_id` and `confirmed=true`.
   The review is single-use, expires in five minutes and covers one unchanged entry.
3. Only after `deleted` should you log a replacement. If the result is
   uncertain, check Google Health before taking further action.

Only entries logged through this installation for the current account since
deletion support was installed are eligible. Synced tracker records and
previous exports are untouched. The client must ask the user to confirm
the deletion. The server verifies the review and confirmation flag but cannot
verify a conversation between an agent and its user.

## Personal dashboard

Open `/app/` on the same origin as your server. Use your invitation on
the first visit. Returning users sign in with their previously linked Google
account. Subsequent login requests profile access to check identity. The
existing Google connection supplies the data.
The dashboard is read-only. Sign out to end the browser session. MCP grants
remain active independently.

Select an end date and 7, 14 or 30 days. Choose a card to change the chart.
Cards show the latest measurement in the period and its date. Averages
include only recorded days. A dash means no value was returned. Multiple
sleep sessions are grouped by the local date of waking. Google records are
requested on demand, subject to the server's response cache.

The Docker image includes the dashboard in OAuth mode. For installation
without Docker see [frontend setup](frontend/README.md).

## Owner dashboard

Use **Приглашения** to manage access and **Статистика** for [usage reports](#statistics).

After initial enrollment, set `HEALTH_ADMIN_USER_ID` to the internal UUID returned
by `add-user` for the verified owner. Restart the OAuth service, then visit
`/admin` on your HTTPS origin and sign in with that Google account. Leave the
setting empty to disable owner management and invitation redemption.

Create a link for 15 minutes, one hour or 24 hours. Send it privately. The label
helps you recognize the invitation. It does not restrict which Google account
can redeem it. The first successful account binding consumes the invitation.
Revoke unused links or disable connected guests from the dashboard. Disabling
revokes their browser and MCP sessions and drops stored Google credentials. It does not
delete historical exports, cached data or the user's records at Google.

## Install and run locally (forwarded mode)

```sh
python3 -m venv .venv
source .venv/bin/activate
pip install -e '.[test]'
cp .env.example .env
chmod 600 .env
```

Set `GOOGLE_CLIENT_SECRETS_FILE` in the private `.env` to the downloaded Google
OAuth client JSON. Obtain a refresh token using your own OAuth client and the
seven scopes below. Never paste credentials into an assistant or public issue.

```sh
google-health-hub add-user owner --credentials-file .secrets/client.env
google-health-hub serve --transport http
```

`add-user` generates a personal MCP key, writes it directly to a mode-0600 file,
and stores only its hash in SQLite. Add `GOOGLE_REFRESH_TOKEN` to that client file
or supply it through the client process environment.

The endpoint is `http://127.0.0.1:8767/mcp`. `/healthz` is a public liveness check.
Use HTTPS for every non-loopback connection. Relative file paths resolve from
the server working directory; launch from the repository root.

## Connect clients in forwarded mode

| Header | Purpose |
| --- | --- |
| `Authorization: Bearer …` | Personal MCP key |
| `X-Google-Refresh-Token` | User's Google refresh token |
| `X-Google-Client-Id`, `X-Google-Client-Secret` | Optional pair for a separate OAuth app |

Without the optional pair, the configured server OAuth client is used. Refresh
tokens must belong to that client. This mode uses manually provisioned credentials.

For Codex, adapt `examples/codex-http.toml`. The private `http_headers_helper`
loads credentials outside tool arguments. **Do not run the `headers` command in
an agent-visible terminal:** its stdout intentionally carries credentials through
the MCP client's private subprocess pipe. `examples/codex-env.toml` shows env
header injection. A `.env` file does not populate Codex's process environment.

Clients without configurable headers can use the OAuth mode below. Alternatively
run one local copy per user:

```sh
google-health-hub serve --transport stdio --credentials-file .secrets/client.env
```

## Browser login (OAuth mode)

Use an HTTPS origin, register `<origin>/oauth/google/callback` on the Google web
OAuth client, and configure:

```dotenv
AUTH_MODE=oauth
PUBLIC_BASE_URL=https://health.example.com
TOKEN_KEY_FILE=/private/path/token-keys.json
```

Create the key file once with `google-health-hub init-vault --key-file ...`.
Never regenerate it over an existing deployment. Keep an encrypted backup of the
key ring separate from database backups. Google client credentials remain in the
server's private OAuth JSON file.

Use the [client instructions](#connect-a-client) with your HTTPS origin.
The server supports discovery,
dynamic client registration, authorization code + S256 PKCE, token refresh and
revocation. It does not fetch Client ID Metadata Documents.

The server displays explicit consent identifying the client and its callback
before sending the browser to Google. For initial owner enrollment, the operator
runs `add-user` and privately gives that user the generated invitation key.
In OAuth mode this key is accepted only during enrollment, never as an HTTP bearer
credential. First enrollment binds it to the verified Google account. Later
logins use that account and can leave the invitation field blank.

Google refresh tokens are AES-GCM encrypted in SQLite, bound to their user and
OAuth client. MCP access tokens last 15 minutes; MCP refresh tokens last 30 days
from issuance and rotate on use. Replaying a spent refresh token revokes its
entire token family. Only hashes of MCP tokens and authorization codes are stored.

`disconnect-google <label>` deletes the encrypted Google connection and revokes
browser and MCP sessions, but does not revoke consent at Google or delete cached health records
and exports. `revoke-user <label>` disables all further access for the user in both
modes. New browser authorization may be needed when Google revokes or expires its
refresh token.

For migration, `import-google <label> --credentials-stdin` accepts a JSON object
with a `refresh_token` through a **private pipe**, verifies Google identity and
stores the encrypted connection. Never pass the token as a command-line argument
or print that input in an agent-visible terminal.

## Reading and exporting

| Tool | Purpose |
| --- | --- |
| `list_data_types` | Catalog, supported read operations and scopes |
| `get_data_status` | Verify access and inspect granted scopes |
| `get_profile`, `get_settings`, `get_devices` | Account and synchronization context |
| `query_data` | Query any supported type |
| `next_page` | Continue a query using its opaque cursor |
| `get_record` | Fetch one complete record where supported |
| `get_sleep`, `get_workouts` | Convenient specialized queries |
| `get_health_summary` | Daily overview with logged nutrition, hydration, activity, body measurements, sleep and recovery |
| `export_data` | Start/resume a private JSONL export |
| `export_workout_route` | Explicit TCX export, potentially containing GPS |
| `read_export` | Read a private export in bounded text chunks |

Start with `get_health_summary` for a general overview. It returns daily totals
for logged calories, macronutrients, water, total and active calories burned,
steps, distance and active zone minutes. It also includes weight, body fat,
resting heart rate, HRV, SpO₂, respiratory rate, sleep temperature, sleep
sessions and workouts. Check each metric for errors and continuation cursors.
For meal names and times, use `query_data` with `data_type="nutrition-log"`
and `mode="reconcile"` over the same dates.

Ranges are **start-inclusive, end-exclusive**. Date-only inputs use recorded civil
time. Sleep is selected by END time. Daily metrics require dates; physical rollups
require timezone-aware timestamps. Food catalogs have no time filter. Profile
and settings are current snapshots, not historical versions.

`query_data` modes: `auto`, `list`, `reconcile`, `dailyRollup`, `rollup`. Auto prefers
reconcile to avoid overlapping device records. Daily rollups use one-day windows;
physical rollups accept `window_seconds`. Large rollup ranges are chunked within
Google's 14/90-day limits while preserving aggregation window boundaries.

**Empty pages may still have `next_cursor`.** Continue until `complete=true`.
Missing values never become zeros. Page sizes are bounded to 100 (25 for sleep
and exercise). Cursors expire after 24 hours and are bound to the user and their
Google credentials. Reauthorization may require restarting a query.

Exports run in bounded batches: call again with `export_id` until complete,
within 24 hours between batches. `/exports/<id>` requires the same user's MCP
key. Download outside model context, or explicitly use `read_export` to return
bounded chunks to the agent. Files remain private on the server until
the operator removes them; no anonymous download URLs are generated.

## Multiple users

```sh
google-health-hub add-user friend --credentials-file .secrets/friend.env
google-health-hub revoke-user friend
```

Deliver the key privately. In forwarded mode each friend keeps their Google token
on their own computer; in OAuth mode they use the key to enroll through browser
login. HTTP requests never inherit the owner's refresh token. First access
binds a user to the verified Google Health identity. Caches, cursors and exports
are isolated by owner. Switching Google accounts requires a new MCP user.

## Statistics

```sh
google-health-hub stats --days 30
google-health-hub prune
```

Reports include calls/errors/average latency by tool, daily activity, active users,
per-user counts, upstream requests, cache hits and returned-record counts.
The owner can also open **Статистика** in `/admin` for a 7, 30 or 90 day
view of tool usage, including today in UTC. Select a bar to see that day's
calls and active users. The dashboard excludes transport authentication
attempts and file downloads. It shows aggregate counts without user IDs.

Usage events contain UTC time, opaque user ID, tool name, outcome, duration,
fixed error code and counters. The same events are logged as JSON on stderr.
No tool arguments, health values, date ranges, tokens or IP addresses are logged.
Tool names themselves reveal the requested category, so restrict log access.
SDK schema validation failures before handler execution are not handler calls;
transport authentication failures have separate events.

The response cache uses the same 30-second default for current and historical
data (`CACHE_TTL_SECONDS`). Startup and `prune` remove expired cache entries,
cursors, OAuth transactions and grants, plus usage events older than 90 days.
The systemd deployment includes a daily timer.
TTL invalidates cached results but does not guarantee secure disk erasure.

## Development

The [backend](backend/health_hub/) shares one Google client and SQLite store.
Starlette hosts the HTTP application. FastMCP serves the MCP tools. The
[frontend](frontend/README.md) uses React, TypeScript and Vite. Python
installation works without Node.js. The Docker build compiles the browser assets in a separate Node.js stage.

```sh
ruff check backend tests scripts
ruff format --check backend tests scripts
pytest -q
google-health-hub smoke
python scripts/verify_live.py
python scripts/verify_flow.py
```

Tests are offline with fake credentials. The final three commands explicitly use
real credentials but print only statuses/counts. Live MCP verification requires
a running HTTP server. MCP SDK is pinned to its maintained 1.x API; upgrade major
versions deliberately and re-run transport integration tests.

See `CONTRIBUTING.md`, `SECURITY.md`, and `deploy/README.md`.

## Google scopes

In Google Auth Platform → Data Access, declare the scopes used by your installation.
Full MCP access uses seven read scopes with the prefix `https://www.googleapis.com/auth/googlehealth.`:

```text
activity_and_fitness.readonly
health_metrics_and_measurements.readonly
sleep.readonly
profile.readonly
settings.readonly
nutrition.readonly
location.readonly
```

A dashboard invitation uses only activity, health metrics, sleep, profile
and nutrition. Settings and location access are requested during a separate
MCP connection. For optional MCP logging, also declare these scopes with the
same prefix:

```text
health_metrics_and_measurements.writeonly
nutrition.writeonly
activity_and_fitness.writeonly
sleep.writeonly
```

See [Google permissions](https://developers.google.com/health/scopes).
Listing a scope does not update existing grants or complete Google verification.

The documentation/privacy website is published from `docs/` at
https://michael-bill.github.io/google-health-hub/.
