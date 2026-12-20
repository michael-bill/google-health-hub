"""Owner-only invitation management, independent of MCP bearer tokens."""

import html
import re
import secrets
import time
from datetime import UTC, datetime

from starlette.requests import Request
from starlette.responses import RedirectResponse
from starlette.routing import Route

from health_hub.core.errors import HealthError
from health_hub.core.store import digest

from . import dashboard
from .connection_pages import (
    INVITE_COOKIE,
    connection_page,
    language,
    localized_attr,
    localized_page,
    text,
)
from .invitations import COPY, connection_guide, copy_field, join_page
from .pages import SECURE_HEADERS, hidden

ADMIN_COOKIE = "__Host-health-admin"
LIFETIMES = {
    "15": ("15 минут", "15 minutes"),
    "60": ("1 час", "1 hour"),
    "1440": ("24 часа", "24 hours"),
}


def when(ts):
    moment = datetime.fromtimestamp(ts, UTC)
    return text(f"{moment:%d.%m.%Y %H:%M} UTC", f"{moment:%Y-%m-%d %H:%M} UTC")


def session_csrf(session):
    return digest("admin-form:" + session)


class Admin:
    def __init__(self, provider):
        self.provider = provider
        self.store = provider.store
        self.repository = provider.repository
        self.owner = provider.settings.admin_user_id

    def routes(self):
        if not self.owner:
            return []
        return [
            Route("/admin", self.dashboard, methods=["GET", "POST"]),
            Route("/join", self.join, methods=["GET", "POST"]),
        ]

    def sign_in(self, account: str):
        session = secrets.token_urlsafe(32)
        with self.store.connect() as db:
            user = db.execute(
                "SELECT id FROM users WHERE id=? AND enabled=1 AND account_hash=?",
                (self.owner, digest(account)),
            ).fetchone()
            if not self.owner or not user:
                raise HealthError("OWNER_LOGIN_REQUIRED")
            db.execute(
                "INSERT INTO admin_sessions VALUES(?,?,?)",
                (digest(session), self.owner, time.time() + 3600),
            )
        response = RedirectResponse("/admin", 303, headers=SECURE_HEADERS)
        response.set_cookie(
            ADMIN_COOKIE, session, max_age=3600, secure=True, httponly=True, samesite="lax"
        )
        return response

    def authenticated(self, session):
        with self.store.connect() as db:
            return bool(
                session
                and db.execute(
                    "SELECT 1 FROM admin_sessions a JOIN users u ON u.id=a.owner "
                    "WHERE a.hash=? AND a.owner=? AND a.expires_at>? AND u.enabled=1",
                    (digest(session), self.owner, time.time()),
                ).fetchone()
            )

    async def dashboard(self, request: Request):
        session = request.cookies.get(ADMIN_COOKIE, "")
        lang = language(request)
        if request.method == "GET":
            if self.authenticated(session):
                if request.query_params.get("view") == "stats":
                    days = request.query_params.get("days", "30")
                    if days not in dashboard.PERIODS:
                        days = "30"
                    report = self.store.stats(int(days), tools_only=True)
                    return dashboard.stats_page(lang, report, self.logout_form(session))
                return self.render(lang, session)
            return localized_page(
                lang,
                "Управление доступом",
                "Manage access",
                "<section><p>"
                + text(
                    "Войдите через Google с аккаунтом владельца сервера. "
                    "Для проверки аккаунта нужен доступ к профилю Google Health.",
                    "Sign in with the server owner's Google account. "
                    "Google Health profile access is needed to verify the account.",
                )
                + '</p><form method="post"><button name="action" value="login">'
                + text("Войти через Google", "Sign in with Google")
                + "</button></form></section>",
            )
        if request.headers.get("origin") != self.provider.origin:
            return self.denied(lang)
        form = await request.form()
        action = form.get("action")
        if action == "login":
            return self.provider.start_browser_login(lang, admin=True)
        if not self.authenticated(session) or not secrets.compare_digest(
            session_csrf(session).encode(), str(form.get("csrf", "")).encode()
        ):
            return self.denied(lang)
        if action == "create":
            label = str(form.get("label", "")).strip()
            minutes = str(form.get("minutes", ""))
            if not 1 <= len(label) <= 64 or not label.isprintable() or minutes not in LIFETIMES:
                return self.render(lang, session, invalid_invitation=True)
            token = "gh_" + secrets.token_urlsafe(32)
            now = time.time()
            expires = now + int(minutes) * 60
            with self.store.connect() as db:
                db.execute(
                    "INSERT INTO invitations(id,token_hash,label,created_at,expires_at) VALUES(?,?,?,?,?)",
                    (secrets.token_hex(16), digest(token), label, now, expires),
                )
            return self.render(lang, session, token=token)
        redirect = RedirectResponse("/admin", 303, headers=SECURE_HEADERS)
        with self.store.connect() as db:
            if action == "logout":
                db.execute("DELETE FROM admin_sessions WHERE hash=?", (digest(session),))
                redirect.delete_cookie(ADMIN_COOKIE, secure=True, httponly=True)
                return redirect
            if action not in ("revoke", "disable"):
                return self.denied(lang)
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT member FROM invitations WHERE id=? AND revoked_at IS NULL",
                (str(form.get("id", "")),),
            ).fetchone()
            if (
                not row
                or (action == "disable") != bool(row["member"])
                or row["member"] == self.owner
            ):
                return self.denied(lang)
            if row["member"]:
                db.execute("UPDATE users SET enabled=0 WHERE id=?", (row["member"],))
                self.repository.disconnect(db, row["member"])
            db.execute("UPDATE invitations SET revoked_at=? WHERE id=?", (time.time(), form["id"]))
        return redirect

    @staticmethod
    def denied(lang):
        return localized_page(
            lang,
            "Действие недоступно",
            "Action unavailable",
            '<p><a href="/admin">'
            + text("Вернуться к приглашениям", "Back to invitations")
            + "</a></p>",
            status=403,
        )

    @staticmethod
    def logout_form(session):
        return (
            f'<form method="post" action="/admin">{hidden("csrf", session_csrf(session))}'
            '<button class="secondary" name="action" value="logout">'
            + text("Выйти", "Sign out")
            + "</button></form>"
        )

    def render(self, lang, session, token="", *, invalid_invitation=False):
        csrf = hidden("csrf", session_csrf(session))
        with self.store.connect() as db:
            rows = db.execute(
                "SELECT i.id, i.label, i.member, i.revoked_at, i.used_at, i.expires_at, u.enabled "
                "FROM invitations i LEFT JOIN users u ON u.id=i.member "
                "ORDER BY i.created_at DESC"
            ).fetchall()
        parts = [
            dashboard.tabs(stats=False),
            '<div class="line"><p class="muted">'
            + text("Доступ друзей к своим данным", "Give friends access to their own data")
            + f"</p>{self.logout_form(session)}</div>",
        ]
        if token:
            parts.append(
                '<section class="ok"><strong>'
                + text("Одноразовая ссылка готова", "Your one-time link is ready")
                + "</strong><p>"
                + text(
                    "Отправьте её лично. Ссылка показывается только сейчас. "
                    "Её сможет использовать первый вошедший по ней пользователь.",
                    "Share it privately. This is the only time the link is shown. "
                    "The first person to sign in with it can redeem it.",
                )
                + "</p>"
                + copy_field(
                    text("Ссылка", "Link"), self.provider.origin + "/join#" + token, "link"
                )
                + "</section>"
            )
            parts.append(
                '<a href="/admin">'
                + text("Создать ещё одно приглашение", "Create another invitation")
                + "</a>"
            )
        else:
            parts.append(self.invitation_form(lang, csrf))
        if invalid_invitation:
            parts.append(
                '<p role="alert">'
                + text(
                    "Укажите имя до 64 символов и выберите срок действия.",
                    "Enter a name of up to 64 characters and choose when the link expires.",
                )
                + "</p>"
            )
        parts.append(
            "<h2>"
            + text("Приглашения и доступ", "Invitations and access")
            + "</h2><small>"
            + text(
                "Срок ссылки ограничивает только первый вход. "
                "После подключения доступ сохраняется, пока его не отключат.",
                "The link expires after the selected time. "
                "Connected users keep access until you disable it.",
            )
            + "</small>"
        )
        if not rows:
            parts.append(
                "<section>" + text("Пока нет приглашений", "No invitations yet") + "</section>"
            )
        for row in rows:
            parts.append(self.card(row, csrf))
        return localized_page(
            lang,
            "Приглашения",
            "Invitations",
            "".join(parts),
            script=COPY,
            style=dashboard.STYLE,
        )

    @staticmethod
    def invitation_form(lang, csrf):
        placeholder = localized_attr("placeholder", lang, "Например, Саша", "For example, Alex")
        options = []
        for minutes, (ru, en) in LIFETIMES.items():
            label = localized_attr("label", lang, ru, en)
            name = ru if lang == "ru" else en
            selected = " selected" if minutes == "60" else ""
            options.append(f'<option value="{minutes}" {label}{selected}>{name}</option>')
        return (
            f'<form method="post">{csrf}<fieldset><label>'
            + text("Имя друга", "Friend’s name")
            + f'<input name="label" {placeholder} required maxlength="64"></label><label>'
            + text("Срок действия", "Expires in")
            + '<select name="minutes">'
            + "".join(options)
            + '</select></label><button name="action" value="create">'
            + text("Создать приглашение", "Create invitation")
            + "</button></fieldset></form>"
        )

    @staticmethod
    def card(row, csrf):
        action = ""
        button = ""
        if row["revoked_at"] or row["enabled"] == 0:
            status = (
                text("Доступ отключён", "Access disabled")
                if row["member"]
                else text("Ссылка отозвана", "Link revoked")
            )
        elif row["member"]:
            status = text("Подключён · ", "Connected · ") + when(row["used_at"])
            action, button = "disable", text("Отключить доступ", "Disable access")
        elif row["expires_at"] <= time.time():
            status = text("Срок ссылки истёк", "Link expired")
        else:
            status = text("Ждёт входа до ", "Waiting for sign-in until ") + when(row["expires_at"])
            action, button = "revoke", text("Отозвать ссылку", "Revoke link")
        control = ""
        if action:
            control = (
                f'<form method="post">{csrf}{hidden("id", row["id"])}'
                f'<button class="secondary danger" name="action" value="{action}">{button}</button></form>'
            )
        return (
            f"<article><div><strong>{html.escape(row['label'])}</strong><small>{status}</small></div>"
            f"{control}</article>"
        )

    async def join(self, request: Request):
        if request.method == "GET":
            return join_page(language(request))
        if request.headers.get("origin") != self.provider.origin:
            return self.denied(language(request))
        form = await request.form()
        lang = language(request, form.get("lang"))
        token = str(form.get("invite", ""))
        if not re.fullmatch(r"gh_[a-zA-Z0-9_-]{43}", token):
            return self.invalid(lang)
        invitation = self.repository.active_invitation(token)
        if not invitation:
            return self.invalid(lang)
        response = connection_guide(lang, self.provider.resource, token)
        response.set_cookie(
            INVITE_COOKIE,
            token,
            secure=True,
            httponly=True,
            samesite="lax",
            max_age=max(0, int(invitation["expires_at"] - time.time())),
        )
        return response

    @staticmethod
    def invalid(lang):
        return connection_page(
            lang,
            "Ссылка недействительна",
            "Invalid invitation",
            '<p lang="ru">Попросите владельца прислать новое приглашение.</p>'
            '<p lang="en">Ask the owner for a new invitation.</p>',
            status=400,
        )
