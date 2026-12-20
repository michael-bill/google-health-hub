# Credential and data boundaries

## Authentication modes

- `forwarded`: manually provisioned MCP keys identify users; only hashes are
  stored. Users forward Google credentials on each request. The server does not
  persist those credentials. This mode also supports local stdio.
- `oauth`: browser consent and Google OAuth establish server-side connections.
  Google refresh tokens and registered OAuth client secrets are AES-GCM encrypted
  in SQLite. The versioned key ring must be kept outside the database and Git.
  Associated data binds ciphertext to its user/client or transaction purpose.
  MCP grants use independent opaque tokens; only hashes are persisted. Access
  tokens expire after 15 minutes. Refresh tokens rotate and expire after 30 days;
  reuse of a spent refresh token revokes its family.
- Modes are explicit: OAuth HTTP never accepts legacy keys or Google headers as
  an alternative authentication mechanism. Forwarded mode does not expose OAuth
  endpoints. Dynamic client registration is not user registration: a user still
  needs an invitation or an already linked Google account.

## OAuth controls

The SDK validates client authentication, redirect URI equality, scopes and S256
PKCE. Our provider binds the audience to the configured MCP resource; enforces
atomic single-use authorization codes; checks Google identity; and separates MCP
tokens from Google credentials. Google callback state is one-time, expires after
ten minutes and is bound to an HttpOnly/Secure browser cookie. A same-origin,
CSRF-protected explicit consent step precedes the Google redirect. The callback
never logs tokens or codes. Client ID Metadata Documents are not fetched; DCR
and stored clients are supported. Public OAuth endpoints have bounded bodies,
registration capacity and in-process rate limiting.

## Personal dashboard

The optional browser dashboard runs on the server's HTTPS origin.
A valid invitation and a same-origin POST to `/join` can start enrollment
with the activity, metrics, nutrition, sleep and profile read scopes. The
server verifies Google identity and scopes and rechecks the invitation in
the account-binding transaction. This flow issues no MCP grant. A subsequent
MCP connection needs explicit consent for that client.

Returning users sign in with a profile-only Google login. Both paths use
single-use state, PKCE and browser binding. The eight-hour HttpOnly cookie is separate from
admin and MCP authentication. SQLite stores only a session hash, owner and
expiry. Logout removes the session. Disconnect removes all web sessions for
the account. Login and logout require a same-origin POST.

The summary endpoint checks the active user and Google identity, including
before cached reads. It takes only a date and a bounded period, resolves its
own user and returns a read-only projection of the data. There is no CORS
grant. Private responses are marked no-store. Never expose source directories
or private files through the frontend asset path.

## Optional writes and invitations

- The server asks for explicit user consent on each connection. Reading
  (`health:read`) is required. Creating (`health:write`) and deleting
  (`health:delete`) are separate, unchecked options. The server determines
  the issued scopes from that form and the Google grant. The OAuth response
  reports the actual scopes, which can differ from the client's initial
  request, including a request for read access alone. Review the client and
  callback carefully before granting either option.
- Mutation tools require the corresponding MCP permission and a matching
  Google category on both the original and current Google grants. Refresh
  can only narrow permissions. OAuth sessions use an additional encrypted
  Google credential per write-enabled token family.
- The owner-only statistics view aggregates the existing usage log. Access
  requires the same Google owner session as the invitation dashboard.
- Six typed create operations are exposed. A hash of the normalized entry,
  owner, receipt time and resulting record ID support duplicate prevention.
  No raw input is stored in this receipt. Distinct or delayed submissions can
  still produce duplicates. Review estimates and authorize tools individually.
- A deletion requires a matching owner and a hash of the type and ID from a
  confirmed creation. The server checks fresh Google data against a five-minute
  review bound to the OAuth token family. It accepts a single record per request.
  The client is responsible for obtaining the user's confirmation. Require
  interactive approval for the destructive `delete_record` tool in trusted clients.
  Disconnecting Google clears the local deletion history for that owner.
- The optional admin session requires a fresh Google identity check against the
  configured bound user. It expires in one hour. MCP access alone cannot manage
  invitations. Invite secrets travel in the link fragment and a same-origin
  POST, never in MCP arguments. Protect the entire link like a password.
- A link is a bearer invitation for one initial registration, not a time limit
  on subsequent access. Validation, redemption and account binding are atomic.
  Guests cannot change the configured owner.

## Operational limits

- Use TLS for non-loopback connections. Disable proxy access logs containing
  callback query strings, and never dump headers or token endpoint bodies.
- A Google identity check precedes health tools, including cached reads. Tool
  arguments cannot switch users or override upstream hosts.
- Google access tokens exist only in process memory. The running application and
  its machine administrator can access decrypted credentials. Encryption protects
  a database-only leak, not full server compromise.
- Health cache and export files are **not encrypted by the application**. Use
  encrypted disks, private backups and restrictive filesystem permissions.
- Files use private permissions. This does not isolate processes under the same
  OS account. The systemd deployment uses a dedicated unprivileged account.
- Downloading an export requires its owner's current MCP bearer credential, but
  does not re-check Google consent. Revoking Google consent alone does not delete
  prior exports. In OAuth mode disconnecting the server connection revokes MCP
  grants; in either mode disabling the user blocks access. Delete stored copies
  separately when requested.
- Run one worker with SQLite; export locks and rate limits are in-process. The
  provided systemd unit sets a memory limit and a daily retention timer.
- Back up the encryption key ring separately. Losing it requires reconnecting
  users. Preserve old key versions until all corresponding ciphertext is migrated.

Do not post health records or credentials in public issues. Reproduce problems
using synthetic fixtures and coordinate sensitive security details privately.
