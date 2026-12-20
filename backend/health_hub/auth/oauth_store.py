"""OAuth persistence: encrypted Google credentials and hashed MCP grants."""

import json
import secrets
import sqlite3
import time
import uuid

from mcp.server.auth.provider import AuthorizationCode

from health_hub.core.catalog import GOOGLE_WRITES, MUTATIONS
from health_hub.core.errors import HealthError
from health_hub.core.google import Credentials
from health_hub.core.store import Store, digest

from .vault import TokenVault


class OAuthStore:
    def __init__(self, store: Store, vault: TokenVault, client_id: str, client_secret: str):
        self.store, self.vault = store, vault
        self.client_id, self.client_secret = client_id, client_secret
        with store.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS google_connections (
                    owner TEXT PRIMARY KEY, account_hash TEXT NOT NULL UNIQUE,
                    client_id TEXT NOT NULL, encrypted_refresh TEXT NOT NULL,
                    scopes TEXT NOT NULL, updated_at REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS oauth_clients (
                    id TEXT PRIMARY KEY, payload TEXT NOT NULL, created_at REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS oauth_pending (
                    id TEXT PRIMARY KEY, client_id TEXT NOT NULL, params TEXT NOT NULL,
                    expires_at REAL NOT NULL, csrf_hash TEXT, browser_hash TEXT,
                    google_state_hash TEXT UNIQUE, encrypted_verifier TEXT, invite_owner TEXT);
                CREATE TABLE IF NOT EXISTS oauth_codes (
                    hash TEXT PRIMARY KEY, payload TEXT NOT NULL, expires_at REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS oauth_grants (
                    hash TEXT PRIMARY KEY, kind TEXT NOT NULL, owner TEXT NOT NULL,
                    client_id TEXT NOT NULL, scopes TEXT NOT NULL, resource TEXT NOT NULL,
                    family TEXT NOT NULL, expires_at REAL NOT NULL, revoked INTEGER NOT NULL DEFAULT 0);
                CREATE INDEX IF NOT EXISTS oauth_grant_family ON oauth_grants(family);
                CREATE TABLE IF NOT EXISTS google_write_grants (
                    family TEXT PRIMARY KEY, owner TEXT NOT NULL, client_id TEXT NOT NULL,
                    encrypted_refresh TEXT NOT NULL, scopes TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS web_sessions (
                    hash TEXT PRIMARY KEY, owner TEXT NOT NULL, expires_at REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS admin_sessions (
                    hash TEXT PRIMARY KEY, owner TEXT NOT NULL, expires_at REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS invitations (
                    id TEXT PRIMARY KEY, token_hash TEXT UNIQUE NOT NULL, label TEXT NOT NULL,
                    created_at REAL NOT NULL, expires_at REAL NOT NULL,
                    revoked_at REAL, used_at REAL, member TEXT UNIQUE);
            """)
        self.prune()

    def prune(self):
        now = time.time()
        with self.store.connect() as db:
            db.execute("DELETE FROM oauth_pending WHERE expires_at<?", (now,))
            db.execute("DELETE FROM oauth_codes WHERE expires_at<?", (now,))
            # Keep spent refresh tokens until expiry to detect replay and revoke a family.
            db.execute("DELETE FROM oauth_grants WHERE expires_at<?", (now,))
            db.execute("DELETE FROM web_sessions WHERE expires_at<=?", (now,))
            db.execute("DELETE FROM admin_sessions WHERE expires_at<=?", (now,))
            db.execute(
                "DELETE FROM invitations WHERE member IS NULL AND expires_at<?",
                (now - 30 * 86400,),
            )
            db.execute("""
                DELETE FROM google_write_grants AS w WHERE NOT EXISTS (
                    SELECT 1 FROM oauth_grants g WHERE g.family=w.family AND g.revoked=0
                ) AND NOT EXISTS (SELECT 1 FROM oauth_codes c WHERE c.hash=w.family)
            """)

    def enroll_dashboard(
        self, account: str, refresh: str | None, scopes: list[str], invitation: str
    ):
        """Link a new guest without ever replacing a returning user's MCP credentials."""
        if not invitation.startswith("invite:"):
            raise HealthError("INVITATION_INVALID")
        try:
            self.save_connection(account, refresh, scopes, invitation)
        except HealthError as exc:
            if exc.code != "ACCOUNT_ALREADY_LINKED_LEAVE_INVITATION_EMPTY":
                raise
            # The verified account can already sign in. Leave this link available.

    def save_connection(
        self,
        account: str,
        refresh: str | None,
        scopes: list[str],
        invite_owner=None,
        *,
        authorization_code: tuple[str, AuthorizationCode] | None = None,
    ):
        write_family = (
            authorization_code[0]
            if authorization_code and MUTATIONS.intersection(authorization_code[1].scopes)
            else None
        )
        account_hash = digest(account)
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            uid = self.resolve_owner(db, account_hash, invite_owner)
            old = db.execute("SELECT * FROM google_connections WHERE owner=?", (uid,)).fetchone()
            context = f"google:{uid}:{self.client_id}"
            if write_family and not refresh:
                raise HealthError("GOOGLE_REFRESH_TOKEN_MISSING_RECONNECT")
            if refresh:
                encrypted = self.vault.seal(refresh, context)
            elif (
                old
                and old["client_id"] == self.client_id
                and set(scopes).issubset(json.loads(old["scopes"]))
            ):
                encrypted = old["encrypted_refresh"]
            else:
                raise HealthError("GOOGLE_REFRESH_TOKEN_MISSING_RECONNECT")
            db.execute("UPDATE users SET account_hash=? WHERE id=?", (account_hash, uid))
            if not write_family or not old or old["client_id"] != self.client_id:
                db.execute(
                    "INSERT OR REPLACE INTO google_connections VALUES(?,?,?,?,?,?)",
                    (uid, account_hash, self.client_id, encrypted, json.dumps(scopes), time.time()),
                )
            if write_family:
                # Each client keeps the exact Google consent it received. Reconnecting
                # a second client cannot expand the first one's permissions.
                allowed = sorted(set(GOOGLE_WRITES).intersection(scopes))
                db.execute(
                    "INSERT INTO google_write_grants VALUES(?,?,?,?,?)",
                    (
                        write_family,
                        uid,
                        self.client_id,
                        self.vault.seal(refresh, f"{context}:{write_family}"),
                        json.dumps(allowed),
                    ),
                )
            if authorization_code:
                code_hash, auth_code = authorization_code
                auth_code.subject = uid
                db.execute(
                    "INSERT INTO oauth_codes VALUES(?,?,?)",
                    (code_hash, auth_code.model_dump_json(), auth_code.expires_at),
                )
        return uid

    def resolve_owner(self, db, account_hash: str, invite_owner: str | None) -> str:
        owner = db.execute(
            "SELECT id FROM users WHERE account_hash=? AND enabled=1", (account_hash,)
        ).fetchone()
        # A link remembered by the browser is only for first-time sign-in.
        if invite_owner and invite_owner.startswith("browser:"):
            if owner:
                return owner["id"]
            return self.accept_invitation(db, invite_owner.removeprefix("browser:"))
        if invite_owner and invite_owner.startswith("invite:"):
            if owner:
                raise HealthError("ACCOUNT_ALREADY_LINKED_LEAVE_INVITATION_EMPTY")
            return self.accept_invitation(db, invite_owner.removeprefix("invite:"))
        elif invite_owner:
            invited = db.execute(
                "SELECT id,account_hash FROM users WHERE id=? AND enabled=1", (invite_owner,)
            ).fetchone()
            if not invited or invited["account_hash"] not in (None, account_hash):
                raise HealthError("GOOGLE_ACCOUNT_MISMATCH")
            if owner and owner["id"] != invite_owner:
                raise HealthError("GOOGLE_ACCOUNT_ALREADY_LINKED")
            owner = invited
        if not owner:
            raise HealthError("INVITATION_REQUIRED")
        return owner["id"]

    @staticmethod
    def accept_invitation(db, invitation_id: str):
        # Consume only inside the same transaction as the verified account binding.
        uid = str(uuid.uuid4())
        now = time.time()
        row = db.execute(
            "UPDATE invitations SET member=?,used_at=? WHERE id=? AND expires_at>? "
            "AND revoked_at IS NULL AND member IS NULL RETURNING id",
            (uid, now, invitation_id, now),
        ).fetchone()
        if not row:
            raise HealthError("INVITATION_EXPIRED_OR_USED")
        db.execute(
            "INSERT INTO users(id,label,token_hash,created_at) VALUES(?,?,?,?)",
            (uid, f"guest-{uid}", digest(secrets.token_urlsafe(48)), now),
        )
        return uid

    def active_invitation(self, token: str | None) -> sqlite3.Row | None:
        if not token:
            return None
        with self.store.connect() as db:
            return db.execute(
                "SELECT id,expires_at FROM invitations WHERE token_hash=? AND expires_at>? "
                "AND revoked_at IS NULL AND member IS NULL",
                (digest(token), time.time()),
            ).fetchone()

    def invitation(self, token: str) -> str:
        row = self.active_invitation(token)
        if not row:
            raise HealthError("INVITATION_EXPIRED_OR_USED")
        return "invite:" + row["id"]

    def writer(self, uid: str, family: str) -> tuple[Credentials, frozenset[str]]:
        with self.store.connect() as db:
            row = db.execute(
                "SELECT w.* FROM google_write_grants w JOIN users u ON u.id=w.owner "
                "WHERE w.owner=? AND w.family=? AND w.client_id=? AND u.enabled=1",
                (uid, family, self.client_id),
            ).fetchone()
        if not row:
            raise HealthError("GOOGLE_WRITE_RECONNECT_REQUIRED")
        context = f"google:{uid}:{self.client_id}:{family}"
        refresh = self.vault.open(row["encrypted_refresh"], context)
        return Credentials(self.client_id, self.client_secret, refresh), frozenset(
            json.loads(row["scopes"])
        )

    def credentials(self, uid: str) -> Credentials:
        with self.store.connect() as db:
            row = db.execute(
                "SELECT c.* FROM google_connections c JOIN users u ON u.id=c.owner "
                "WHERE c.owner=? AND u.enabled=1",
                (uid,),
            ).fetchone()
        if not row or row["client_id"] != self.client_id:
            raise HealthError("GOOGLE_CONNECTION_REQUIRED")
        refresh = self.vault.open(row["encrypted_refresh"], f"google:{uid}:{self.client_id}")
        return Credentials(self.client_id, self.client_secret, refresh)

    @staticmethod
    def revoke_family(db, family: str):
        db.execute("UPDATE oauth_grants SET revoked=1 WHERE family=?", (family,))
        db.execute("DELETE FROM google_write_grants WHERE family=?", (family,))

    @staticmethod
    def disconnect(db, uid: str):
        db.execute("UPDATE oauth_grants SET revoked=1 WHERE owner=?", (uid,))
        db.execute("DELETE FROM google_write_grants WHERE owner=?", (uid,))
        db.execute("DELETE FROM oauth_codes WHERE json_extract(payload, '$.subject')=?", (uid,))
        db.execute("DELETE FROM google_connections WHERE owner=?", (uid,))
        db.execute("DELETE FROM logged_records WHERE owner=?", (uid,))
        db.execute("DELETE FROM web_sessions WHERE owner=?", (uid,))
        db.execute("DELETE FROM admin_sessions WHERE owner=?", (uid,))

    def revoke_user(self, uid: str):
        with self.store.connect() as db:
            self.disconnect(db, uid)

    def grant(self, token: str, kind: str, include_revoked=False):
        with self.store.connect() as db:
            row = db.execute(
                "SELECT g.* FROM oauth_grants g JOIN users u ON u.id=g.owner "
                "JOIN google_connections c ON c.owner=g.owner "
                "WHERE g.hash=? AND g.kind=? AND g.expires_at>? AND u.enabled=1",
                (digest(token), kind, time.time()),
            ).fetchone()
        if not row or (row["revoked"] and not include_revoked):
            return None
        return dict(row)

    def issue(self, db, uid: str, client_id: str, scopes: list[str], resource: str, family=None):
        family = family or uuid.uuid4().hex
        if not MUTATIONS.intersection(scopes):
            db.execute("DELETE FROM google_write_grants WHERE family=?", (family,))
        access, refresh = secrets.token_urlsafe(48), secrets.token_urlsafe(48)
        for value, kind, lifetime in ((access, "access", 900), (refresh, "refresh", 30 * 86400)):
            db.execute(
                "INSERT INTO oauth_grants VALUES(?,?,?,?,?,?,?,?,0)",
                (
                    digest(value),
                    kind,
                    uid,
                    client_id,
                    json.dumps(scopes),
                    resource,
                    family,
                    time.time() + lifetime,
                ),
            )
        return {
            "access_token": access,
            "refresh_token": refresh,
            "token_type": "Bearer",
            "expires_in": 900,
            "scope": " ".join(scopes),
        }
