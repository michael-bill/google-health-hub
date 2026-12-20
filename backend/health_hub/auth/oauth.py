"""MCP OAuth provider with explicit consent and a separate Google OAuth grant."""

import base64
import hashlib
import json
import re
import secrets
import time
from urllib.parse import urlencode, urlsplit

from mcp.server.auth.provider import (
    AccessToken,
    AuthorizationCode,
    AuthorizationParams,
    AuthorizeError,
    OAuthAuthorizationServerProvider,
    RefreshToken,
    RegistrationError,
    TokenError,
    construct_redirect_uri,
)
from mcp.server.auth.routes import create_auth_routes, create_protected_resource_routes
from mcp.server.auth.settings import ClientRegistrationOptions, RevocationOptions
from mcp.shared.auth import OAuthClientInformationFull, OAuthToken
from pydantic import AnyHttpUrl
from starlette.requests import Request
from starlette.responses import JSONResponse, RedirectResponse
from starlette.routing import Route

from health_hub.core.catalog import (
    DASHBOARD_SCOPES,
    DELETE,
    GOOGLE_SCOPE,
    GOOGLE_WRITES,
    MUTATIONS,
    READ,
    SCOPES,
    WRITE,
)
from health_hub.core.errors import HealthError
from health_hub.core.store import digest
from health_hub.web.admin import Admin
from health_hub.web.connection_pages import INVITE_COOKIE, connection_page, language, text
from health_hub.web.consent import connection_error, consent_page
from health_hub.web.home import home_page
from health_hub.web.invitations import connection_guide
from health_hub.web.pages import SECURE_HEADERS

from . import sessions
from .oauth_store import OAuthStore

MCP_SCOPES = [READ, WRITE, DELETE]
ADMIN_LOGIN = "internal-admin"
WEB_LOGIN = "internal-web"


def challenge(verifier: str) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")


class OAuthProvider(OAuthAuthorizationServerProvider[AuthorizationCode, RefreshToken, AccessToken]):
    def __init__(self, settings, repository: OAuthStore, http):
        self.settings, self.repository, self.http = settings, repository, http
        self.store = repository.store
        self.admin = Admin(self)
        self.origin = settings.public_url
        self.resource = self.origin + "/mcp"
        self.callback_url = self.origin + "/oauth/google/callback"

    async def get_client(self, client_id: str):
        with self.store.connect() as db:
            row = db.execute(
                "SELECT payload FROM oauth_clients WHERE id=?", (client_id,)
            ).fetchone()
        if row:
            payload = self.repository.vault.open(row["payload"], "client:" + client_id)
            return OAuthClientInformationFull.model_validate_json(payload)
        return None

    async def register_client(self, client_info: OAuthClientInformationFull):
        redirects = client_info.redirect_uris or []
        if not 1 <= len(redirects) <= 10:
            raise RegistrationError("invalid_redirect_uri", "Provide 1 to 10 redirect URIs")
        for redirect in redirects:
            url = urlsplit(str(redirect))
            secure = url.scheme == "https" and bool(url.hostname)
            loopback = url.scheme == "http" and url.hostname in ("localhost", "127.0.0.1", "::1")
            if not (secure or loopback) or url.fragment or url.username or url.password:
                raise RegistrationError(
                    "invalid_redirect_uri", "Use HTTPS or an HTTP loopback callback"
                )
            if len(str(redirect)) > 2048:
                raise RegistrationError("invalid_redirect_uri", "Redirect URI too long")
        if len(client_info.client_name or "") > 200:
            raise RegistrationError("invalid_client_metadata", "Client name too long")
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT COUNT(*) FROM oauth_clients").fetchone()[0] >= 1000:
                raise RegistrationError("invalid_client_metadata", "Registration capacity reached")
            db.execute(
                "INSERT INTO oauth_clients VALUES(?,?,?)",
                (
                    client_info.client_id,
                    self.repository.vault.seal(
                        client_info.model_dump_json(), "client:" + client_info.client_id
                    ),
                    time.time(),
                ),
            )

    async def authorize(self, client, params: AuthorizationParams):
        if params.resource not in (None, self.resource):
            raise AuthorizeError("invalid_request", "Incorrect resource")
        if not re.fullmatch(r"[A-Za-z0-9_-]{43}", params.code_challenge):
            raise AuthorizeError("invalid_request", "S256 PKCE is required")
        requested = set(params.scopes or [READ])
        if READ not in requested or not requested.issubset(MCP_SCOPES):
            raise AuthorizeError(
                "invalid_scope", "Request health:read with optional health:write and health:delete"
            )
        params.resource = self.resource
        # A request alone never authorizes mutations. Only the consent POST sets them.
        params.scopes = [READ]
        request_id = secrets.token_urlsafe(32)
        self.repository.prune()
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT COUNT(*) FROM oauth_pending").fetchone()[0] >= 500:
                raise AuthorizeError("temporarily_unavailable", "Try again later")
            db.execute(
                "INSERT INTO oauth_pending(id,client_id,params,expires_at) VALUES(?,?,?,?)",
                (digest(request_id), client.client_id, params.model_dump_json(), time.time() + 600),
            )
        return self.origin + "/oauth/consent?request=" + request_id

    def pending(self, request_id):
        with self.store.connect() as db:
            row = db.execute(
                "SELECT * FROM oauth_pending WHERE id=? AND expires_at>?",
                (digest(request_id), time.time()),
            ).fetchone()
        if not row or row["client_id"] in (ADMIN_LOGIN, WEB_LOGIN):
            raise HealthError("AUTHORIZATION_EXPIRED_RESTART_LOGIN")
        return dict(row)

    async def consent(self, request: Request):
        lang = language(request)
        try:
            if request.method == "GET":
                request_id = request.query_params.get("request", "")
                pending = self.pending(request_id)
                client = await self.get_client(pending["client_id"])
                params = AuthorizationParams.model_validate_json(pending["params"])
                csrf = secrets.token_urlsafe(32)
                with self.store.connect() as db:
                    db.execute(
                        "UPDATE oauth_pending SET csrf_hash=? WHERE id=? AND google_state_hash IS NULL",
                        (digest(csrf), pending["id"]),
                    )
                invitation = self.repository.active_invitation(request.cookies.get(INVITE_COOKIE))
                response = consent_page(
                    lang,
                    client.client_name or "MCP",
                    str(params.redirect_uri),
                    request_id,
                    csrf,
                    has_invite=bool(invitation),
                )
                if INVITE_COOKIE in request.cookies and not invitation:
                    response.delete_cookie(INVITE_COOKIE, secure=True, httponly=True)
                response.set_cookie(
                    "__Host-health-consent",
                    csrf,
                    secure=True,
                    httponly=True,
                    samesite="lax",
                    max_age=600,
                )
                return response
            if request.headers.get("origin") != self.origin:
                raise HealthError("CONSENT_ORIGIN_INVALID")
            form = await request.form()
            lang = language(request, form.get("lang"))
            pending = self.pending(str(form.get("request", "")))
            csrf = str(form.get("csrf", ""))
            if (
                not csrf
                or not secrets.compare_digest(
                    csrf, request.cookies.get("__Host-health-consent", "")
                )
                or digest(csrf) != pending["csrf_hash"]
            ):
                raise HealthError("CONSENT_CSRF_INVALID")
            invitation = str(form.get("invite", "")).strip()
            uid = None
            if invitation.startswith("gh_") and len(invitation) == 46:
                uid = self.repository.invitation(invitation)
            elif invitation:
                uid = self.store.authenticate(invitation)
                if not uid:
                    raise HealthError("INVITATION_INVALID")
            elif form.get("use_link") == "yes":
                link = self.repository.active_invitation(request.cookies.get(INVITE_COOKIE))
                if link:
                    uid = "browser:" + link["id"]
            # The user selects the effective grant, including for clients that sent
            # only the default read scope. Return the actual scopes in the token response.
            params = AuthorizationParams.model_validate_json(pending["params"])
            params.scopes = [READ]
            if form.get("create") == "yes":
                params.scopes.append(WRITE)
            if form.get("delete") == "yes":
                params.scopes.append(DELETE)
            google_state, browser, verifier = (secrets.token_urlsafe(32) for _ in range(3))
            with self.store.connect() as db:
                changed = db.execute(
                    "UPDATE oauth_pending SET google_state_hash=?,browser_hash=?,encrypted_verifier=?,invite_owner=?,params=? "
                    "WHERE id=? AND csrf_hash=? AND google_state_hash IS NULL AND expires_at>?",
                    (
                        digest(google_state),
                        digest(browser),
                        self.repository.vault.seal(verifier, "pending:" + pending["id"]),
                        uid,
                        params.model_dump_json(),
                        pending["id"],
                        digest(csrf),
                        time.time(),
                    ),
                ).rowcount
            if not changed:
                raise HealthError("AUTHORIZATION_ALREADY_STARTED")
            scopes = SCOPES + GOOGLE_WRITES if MUTATIONS.intersection(params.scopes) else SCOPES
            return self.google_redirect(scopes, google_state, browser, verifier, lang=lang)
        except HealthError as exc:
            return connection_error(exc.code, lang)

    def start_browser_login(self, lang, *, admin=False, invitation_id=None):
        # Only a validated /join submission can request a new offline connection.
        if invitation_id and (admin or not self.admin.owner or not self.settings.web_dir):
            raise HealthError("INVITATION_INVALID")
        self.repository.prune()
        key, state, browser, verifier = (secrets.token_urlsafe(32) for _ in range(4))
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT COUNT(*) FROM oauth_pending").fetchone()[0] >= 500:
                return connection_page(
                    lang,
                    "Слишком много попыток входа",
                    "Too many pending logins",
                    "<p>" + text("Попробуйте чуть позже.", "Try again later.") + "</p>",
                    status=429,
                )
            db.execute(
                "INSERT INTO oauth_pending(id, client_id, params, expires_at, browser_hash, "
                "google_state_hash, encrypted_verifier, invite_owner) VALUES(?,?,?,?,?,?,?,?)",
                (
                    key,
                    ADMIN_LOGIN if admin else WEB_LOGIN,
                    "{}",
                    time.time() + 600,
                    digest(browser),
                    digest(state),
                    self.repository.vault.seal(verifier, "pending:" + key),
                    "invite:" + invitation_id if invitation_id else None,
                ),
            )
        if invitation_id:
            return self.google_redirect(DASHBOARD_SCOPES, state, browser, verifier, lang=lang)
        return self.google_redirect(
            [GOOGLE_SCOPE + "profile.readonly"], state, browser, verifier, online=True, lang=lang
        )

    def google_redirect(self, scopes, google_state, browser, verifier, *, online=False, lang="ru"):
        url = "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode(
            {
                "client_id": self.settings.client_id,
                "redirect_uri": self.callback_url,
                "response_type": "code",
                "scope": " ".join(scopes),
                "state": google_state,
                "access_type": "online" if online else "offline",
                "prompt": "select_account" if online else "select_account consent",
                "hl": lang,
                "code_challenge_method": "S256",
                "code_challenge": challenge(verifier),
            }
        )
        response = RedirectResponse(url, 303, headers=SECURE_HEADERS)
        # Bind the callback to the browser that started this sign-in or MCP consent.
        response.set_cookie(
            "__Host-health-login",
            browser,
            secure=True,
            httponly=True,
            samesite="lax",
            max_age=600,
        )
        response.delete_cookie("__Host-health-consent", secure=True, httponly=True)
        return response

    async def callback(self, request: Request):
        try:
            state = request.query_params.get("state", "")
            browser = request.cookies.get("__Host-health-login", "")
            if not state or not browser:
                raise HealthError("OAUTH_STATE_INVALID")
            with self.store.connect() as db:
                row = db.execute(
                    "DELETE FROM oauth_pending WHERE google_state_hash=? AND browser_hash=? AND expires_at>? RETURNING *",
                    (digest(state), digest(browser), time.time()),
                ).fetchone()
            if not row:
                raise HealthError("OAUTH_STATE_INVALID")
            if request.query_params.get("error") or not request.query_params.get("code"):
                raise HealthError("GOOGLE_CONSENT_NOT_GRANTED")
            verifier = self.repository.vault.open(row["encrypted_verifier"], "pending:" + row["id"])
            response = await self.http.post(
                "https://oauth2.googleapis.com/token",
                data={
                    "grant_type": "authorization_code",
                    "code": request.query_params["code"],
                    "redirect_uri": self.callback_url,
                    "client_id": self.settings.client_id,
                    "client_secret": self.settings.client_secret,
                    "code_verifier": verifier,
                },
            )
            if response.status_code != 200:
                raise HealthError("GOOGLE_CODE_EXCHANGE_FAILED")
            tokens = response.json()
            granted = tokens.get("scope", "").split()
            browser_login = row["client_id"] in (ADMIN_LOGIN, WEB_LOGIN)
            enrolling = row["client_id"] == WEB_LOGIN and row["invite_owner"] is not None
            if enrolling and not set(DASHBOARD_SCOPES).issubset(granted):
                raise HealthError("GOOGLE_DASHBOARD_SCOPES_MISSING")
            if not browser_login and not set(SCOPES).issubset(granted):
                raise HealthError("GOOGLE_SCOPES_MISSING_RECONNECT")
            identity = await self.http.get(
                "https://health.googleapis.com/v4/users/me/identity",
                headers={"Authorization": "Bearer " + tokens["access_token"]},
            )
            if identity.status_code != 200 or not identity.json().get("healthUserId"):
                raise HealthError("GOOGLE_IDENTITY_UNAVAILABLE")
            if browser_login:
                account = identity.json()["healthUserId"]
                if row["client_id"] == ADMIN_LOGIN:
                    response = self.admin.sign_in(account)
                else:
                    if enrolling:
                        self.repository.enroll_dashboard(
                            account, tokens.get("refresh_token"), granted, row["invite_owner"]
                        )
                    response = sessions.sign_in(self.repository, account)
                    if enrolling:
                        response.delete_cookie(INVITE_COOKIE, secure=True, httponly=True)
                response.delete_cookie("__Host-health-login", secure=True, httponly=True)
                return response
            params = AuthorizationParams.model_validate_json(row["params"])
            code = secrets.token_urlsafe(32)
            has_google_write = bool(set(GOOGLE_WRITES).intersection(granted))
            auth_code = AuthorizationCode(
                code="",
                client_id=row["client_id"],
                scopes=params.scopes if has_google_write else [READ],
                expires_at=time.time() + 120,
                code_challenge=params.code_challenge,
                redirect_uri=params.redirect_uri,
                redirect_uri_provided_explicitly=params.redirect_uri_provided_explicitly,
                resource=self.resource,
            )
            self.repository.save_connection(
                identity.json()["healthUserId"],
                tokens.get("refresh_token"),
                granted,
                row["invite_owner"],
                authorization_code=(digest(code), auth_code),
            )
            response = RedirectResponse(
                construct_redirect_uri(str(params.redirect_uri), code=code, state=params.state),
                303,
                headers=SECURE_HEADERS,
            )
        except HealthError as exc:
            response = connection_error(exc.code, language(request))
        except Exception:
            # Never expose Google's token response or credential-bearing exceptions.
            response = connection_error("GOOGLE_CONNECTION_FAILED", language(request))
        response.delete_cookie("__Host-health-login", secure=True, httponly=True)
        if response.status_code == 303:
            response.delete_cookie(INVITE_COOKIE, secure=True, httponly=True)
        return response

    async def load_authorization_code(self, client, authorization_code):
        with self.store.connect() as db:
            row = db.execute(
                "SELECT payload FROM oauth_codes WHERE hash=? AND expires_at>?",
                (digest(authorization_code), time.time()),
            ).fetchone()
        if row:
            result = AuthorizationCode.model_validate_json(row["payload"])
            if result.client_id == client.client_id:
                result.code = authorization_code
                return result
        return None

    async def exchange_authorization_code(self, client, authorization_code):
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "DELETE FROM oauth_codes WHERE hash=? AND expires_at>? RETURNING payload",
                (digest(authorization_code.code), time.time()),
            ).fetchone()
            if not row:
                raise TokenError("invalid_grant", "Code already used or expired")
            saved = AuthorizationCode.model_validate_json(row["payload"])
            enabled = db.execute(
                "SELECT id FROM users WHERE id=? AND enabled=1", (saved.subject,)
            ).fetchone()
            if saved.client_id != client.client_id or not enabled:
                raise TokenError("invalid_grant", "Grant unavailable")
            result = self.repository.issue(
                db,
                saved.subject,
                client.client_id,
                saved.scopes,
                self.resource,
                family=digest(authorization_code.code)
                if MUTATIONS.intersection(saved.scopes)
                else None,
            )
        return OAuthToken(**result)

    async def load_refresh_token(self, client, refresh_token):
        row = self.repository.grant(refresh_token, "refresh", include_revoked=True)
        if not row or row["client_id"] != client.client_id:
            return None
        if row["revoked"]:
            with self.store.connect() as db:
                self.repository.revoke_family(db, row["family"])
            return None
        return RefreshToken(
            token=refresh_token,
            client_id=row["client_id"],
            scopes=json.loads(row["scopes"]),
            expires_at=int(row["expires_at"]),
            resource=row["resource"],
            subject=row["owner"],
        )

    async def exchange_refresh_token(self, client, refresh_token, scopes):
        failed = False
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT * FROM oauth_grants WHERE hash=? AND kind='refresh'",
                (digest(refresh_token.token),),
            ).fetchone()
            enabled = db.execute(
                "SELECT id FROM users WHERE id=? AND enabled=1", (refresh_token.subject,)
            ).fetchone()
            if not row or row["client_id"] != client.client_id or not enabled:
                raise TokenError("invalid_grant", "Grant unavailable")
            if row["revoked"] or row["expires_at"] <= time.time():
                failed = True
            elif READ not in scopes or not set(scopes).issubset(json.loads(row["scopes"])):
                raise TokenError("invalid_scope", "Scope escalation forbidden")
            if failed:
                self.repository.revoke_family(db, row["family"])
            else:
                db.execute("UPDATE oauth_grants SET revoked=1 WHERE family=?", (row["family"],))
                result = self.repository.issue(
                    db, row["owner"], client.client_id, scopes, row["resource"], row["family"]
                )
        if failed:
            raise TokenError("invalid_grant", "Refresh token already used or expired")
        return OAuthToken(**result)

    async def load_access_token(self, token):
        row = self.repository.grant(token, "access")
        if not row or row["resource"] != self.resource or READ not in json.loads(row["scopes"]):
            return None
        return AccessToken(
            token=token,
            client_id=row["client_id"],
            scopes=json.loads(row["scopes"]),
            expires_at=int(row["expires_at"]),
            resource=row["resource"],
            subject=row["owner"],
            claims={"family": row["family"]},
        )

    async def revoke_token(self, token):
        with self.store.connect() as db:
            row = db.execute(
                "SELECT family FROM oauth_grants WHERE hash=?", (digest(token.token),)
            ).fetchone()
            if row:
                self.repository.revoke_family(db, row["family"])

    @staticmethod
    def public_endpoint(path: str) -> bool:
        return path in {
            "/admin",
            "/app/login",
            "/app/logout",
            "/api/v1/summary",
            "/join",
            "/connect",
            "/",
            "/healthz",
            "/authorize",
            "/token",
            "/register",
            "/revoke",
            "/oauth/consent",
            "/oauth/google/callback",
        } or path.startswith("/.well-known/")

    def homepage(self, request: Request):
        return home_page(
            language(request),
            self.resource,
            web=bool(self.settings.web_dir),
            admin=bool(self.admin.owner),
        )

    def connect(self, request: Request):
        return connection_guide(language(request), self.resource)

    def routes(self):
        routes = create_auth_routes(
            self,
            AnyHttpUrl(self.origin),
            client_registration_options=ClientRegistrationOptions(
                enabled=True, valid_scopes=MCP_SCOPES, default_scopes=MCP_SCOPES
            ),
            revocation_options=RevocationOptions(enabled=True),
        )
        routes.extend(
            create_protected_resource_routes(
                AnyHttpUrl(self.resource),
                [AnyHttpUrl(self.origin)],
                MCP_SCOPES,
                "Google Health MCP",
            )
        )
        routes.extend(
            [
                Route("/oauth/consent", self.consent, methods=["GET", "POST"]),
                Route("/oauth/google/callback", self.callback),
                Route("/", self.homepage),
                Route("/connect", self.connect),
            ]
        )
        routes.extend(self.admin.routes())
        return routes


class OAuthBoundary:
    """Limit public OAuth traffic and enforce resource binding on token requests."""

    def __init__(self, app, provider):
        self.app, self.provider = app, provider
        self.buckets = {}

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        path = scope["path"]
        if not self.provider.public_endpoint(path):
            return await self.app(scope, receive, send)
        now = time.monotonic()
        key = ((scope.get("client") or ("unknown",))[0], path, scope["method"])
        since, count = self.buckets.get(key, (now, 0))
        if now - since >= 60:
            since, count = now, 0
        if len(self.buckets) >= 2000 and key not in self.buckets:
            self.buckets.pop(next(iter(self.buckets)))
        self.buckets[key] = (since, count + 1)
        limit = 120
        if path == "/api/v1/summary":
            limit = 30
        elif path in ("/register", "/admin", "/app/login", "/join") and scope["method"] == "POST":
            limit = 10
        if count >= limit:
            return await JSONResponse(
                {"error": "rate_limited"}, 429, headers={"Retry-After": "60"}
            )(scope, receive, send)
        body = bytearray()
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            body.extend(message.get("body", b""))
            if len(body) > 16384:
                return await JSONResponse({"error": "request_too_large"}, 413)(scope, receive, send)
            if not message.get("more_body"):
                break
        delivered = False

        async def replay():
            nonlocal delivered
            if not delivered:
                delivered = True
                return {"type": "http.request", "body": bytes(body), "more_body": False}
            return await receive()

        # SDK 1.30's revocation model marks the optional client_secret as required.
        # Normalize its absence for public clients without changing authentication.
        if path == "/revoke":
            from urllib.parse import parse_qs

            try:
                form = parse_qs(body.decode(), keep_blank_values=True)
            except (UnicodeError, ValueError):
                return await JSONResponse({"error": "invalid_request"}, 400)(scope, replay, send)
            if "client_secret" not in form:
                body.extend(b"&client_secret=")

        if path == "/token":
            from urllib.parse import parse_qs

            try:
                form = parse_qs(body.decode(), strict_parsing=False)
                resources = form.get("resource", [self.provider.resource])
                if resources != [self.provider.resource]:
                    return await JSONResponse({"error": "invalid_target"}, 400)(scope, replay, send)
            except (UnicodeError, ValueError):
                return await JSONResponse({"error": "invalid_request"}, 400)(scope, replay, send)
        try:
            return await self.app(scope, replay, send)
        except Exception:
            return await JSONResponse(
                {"error": "oauth_request_failed"}, 400, headers=SECURE_HEADERS
            )(scope, replay, send)
