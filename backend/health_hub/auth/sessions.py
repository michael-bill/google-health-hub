"""Read-only browser sessions for existing, active Google connections."""

import secrets
import time

from starlette.responses import RedirectResponse

from health_hub.core.errors import HealthError
from health_hub.core.store import digest
from health_hub.web.pages import SECURE_HEADERS

COOKIE = "__Host-health-hub"
LIFETIME = 8 * 3600


def sign_in(repository, account: str):
    session = secrets.token_urlsafe(32)
    with repository.store.connect() as db:
        inserted = db.execute(
            "INSERT INTO web_sessions(hash, owner, expires_at) "
            "SELECT ?, u.id, ? FROM users u JOIN google_connections c ON c.owner=u.id "
            "WHERE u.enabled=1 AND u.account_hash=? AND c.account_hash=u.account_hash "
            "AND c.client_id=?",
            (digest(session), time.time() + LIFETIME, digest(account), repository.client_id),
        ).rowcount
    if not inserted:
        raise HealthError("GOOGLE_CONNECTION_REQUIRED")
    response = RedirectResponse("/app/", 303, headers=SECURE_HEADERS)
    response.set_cookie(
        COOKIE, session, max_age=LIFETIME, secure=True, httponly=True, samesite="lax"
    )
    return response


def owner(repository, session: str) -> str | None:
    if not session:
        return None
    with repository.store.connect() as db:
        row = db.execute(
            "SELECT s.owner FROM web_sessions s JOIN users u ON u.id=s.owner "
            "JOIN google_connections c ON c.owner=s.owner "
            "WHERE s.hash=? AND s.expires_at>? AND u.enabled=1 "
            "AND u.account_hash=c.account_hash AND c.client_id=?",
            (digest(session), time.time(), repository.client_id),
        ).fetchone()
    return row["owner"] if row else None


def sign_out(repository, session: str):
    with repository.store.connect() as db:
        db.execute("DELETE FROM web_sessions WHERE hash=?", (digest(session),))
    response = RedirectResponse("/app/?signed-out", 303, headers=SECURE_HEADERS)
    response.delete_cookie(COOKIE, secure=True, httponly=True)
    return response
