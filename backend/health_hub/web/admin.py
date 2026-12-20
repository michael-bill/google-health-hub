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
    badge,
    connection_page,
    icon,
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


CONFIRM = """
for (const form of document.querySelectorAll('form[data-access]')) {
  form.addEventListener('submit', event => {
    const ru = document.documentElement.lang === 'ru';
    const name = form.closest('article').querySelector('strong').textContent;
    const message = form.dataset.access === 'disable'
      ? (ru ? 'Отключить кабинет и MCP для «' + name + '»?' : 'Disable dashboard and MCP access for “' + name + '”?')
      : (ru ? 'Отозвать ссылку для «' + name + '»?' : 'Revoke the link for “' + name + '”?');
    if (!confirm(message)) event.preventDefault();
  });
}
"""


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
                '<section class="admin-login"><div class="card-title">'
                + badge("shield", "purple")
                + "<h2>"
                + text("Вход для владельца", "Owner sign-in")
                + "</h2></div><p>"
                + text(
                    "Здесь можно пригласить друзей и посмотреть статистику MCP. Войди с аккаунтом владельца сервера. "
                    "Для проверки аккаунта нужен доступ к профилю Google Health.",
                    "Invite friends and review MCP usage. Sign in with the server owner’s Google account. "
                    "Google Health profile access is needed to verify the account.",
                )
                + '</p><form method="post"><button class="cta" name="action" value="login">'
                + text("Войти через Google", "Sign in with Google")
                + icon("arrow")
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
            + icon("exit", 17)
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
        parts = [dashboard.toolbar(self.logout_form(session), stats=False)]
        if token:
            parts.append(
                '<section class="ok"><div class="card-title">'
                + badge("check", "mint")
                + "<h2>"
                + text("Одноразовая ссылка готова", "Your one-time link is ready")
                + "</h2></div><p>"
                + text(
                    "Отправь ссылку лично. Она показывается только сейчас. Первый новый пользователь, который завершит вход, получит доступ к своим данным.",
                    "Share this link privately. It appears only once. The first new user to complete sign-in can use it to access their own records.",
                )
                + "</p>"
                + copy_field(
                    text("Ссылка", "Link"), self.provider.origin + "/join#" + token, "link"
                )
                + '<a class="link" href="/admin">'
                + icon("create", 17)
                + text("Создать ещё одно приглашение", "Create another invitation")
                + "</a></section>"
            )
        else:
            parts.append(self.invitation_form(lang, csrf))
        if invalid_invitation:
            parts.append(
                '<p role="alert">'
                + text(
                    "Укажи имя до 64 символов и выбери срок действия.",
                    "Enter a name of up to 64 characters and choose when the link expires.",
                )
                + "</p>"
            )
        connected = sum(
            1 for row in rows if row["member"] and row["enabled"] and not row["revoked_at"]
        )
        parts.append(
            '<section class="access"><div class="summary"><div class="line"><h2>'
            + text("Приглашения и доступ", "Invitations and access")
            + '</h2><span class="count">'
            + text(f"Подключено · {connected}", f"Connected · {connected}")
            + "</span></div><small>"
            + text(
                "Срок ссылки ограничивает только первый вход. После подключения доступ можно отключить вручную.",
                "Expiry applies to first sign-in only. You can disable access after someone joins.",
            )
            + "</small></div>"
        )
        if not rows:
            parts.append(
                '<div class="empty">'
                + text("Пока нет приглашений", "No invitations yet")
                + "</div>"
            )
        for row in rows:
            parts.append(self.card(row, csrf))
        parts.append("</section>")
        return localized_page(
            lang,
            "Управление доступом",
            "Manage access",
            "".join(parts),
            script=COPY + CONFIRM,
            style=dashboard.STYLE,
            layout="admin",
        )

    def invitation_form(self, lang, csrf):
        placeholder = localized_attr("placeholder", lang, "Например, Саша", "For example, Alex")
        options = []
        for minutes, (ru, en) in LIFETIMES.items():
            label = localized_attr("label", lang, ru, en)
            name = ru if lang == "ru" else en
            selected = " selected" if minutes == "60" else ""
            options.append(f'<option value="{minutes}" {label}{selected}>{name}</option>')
        description = (
            text(
                "Друг сможет открыть свой кабинет или подключить MCP.",
                "Friends can open their dashboard or connect MCP.",
            )
            if self.provider.settings.web_dir
            else text("Друг сможет подключить MCP.", "Friends can connect MCP.")
        )
        return (
            f'<form method="post">{csrf}<fieldset><div class="card-title">{badge("invite", "purple")}<div>'
            + "<h2>"
            + text("Пригласить друга", "Invite a friend")
            + "</h2>"
            + f"<small>{description}</small></div></div><label>"
            + text("Имя друга", "Friend’s name")
            + f'<input name="label" {placeholder} required maxlength="64"></label><label>'
            + text("Срок действия", "Expires in")
            + '<select name="minutes">'
            + "".join(options)
            + '</select></label><button name="action" value="create">'
            + icon("create", 18)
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
                f'<form method="post" data-access="{action}">{csrf}{hidden("id", row["id"])}'
                f'<button class="secondary danger" name="action" value="{action}">{button}</button></form>'
            )
        return (
            f'<article class="{action}"><span class="glyph" aria-hidden="true">{html.escape(row["label"][:1].upper())}</span>'
            f'<div class="details"><strong>{html.escape(row["label"])}</strong><small>{status}</small></div>'
            f"{control}</article>"
        )

    async def join(self, request: Request):
        if request.method == "GET":
            return join_page(language(request), web=bool(self.provider.settings.web_dir))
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
        action = form.get("action", "mcp")
        if action == "web" and self.provider.settings.web_dir:
            return self.provider.start_browser_login(lang, invitation_id=invitation["id"])
        if action != "mcp":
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
            '<p lang="ru">Попроси владельца прислать новое приглашение.</p>'
            '<p lang="en">Ask the owner for a new invitation.</p>',
            status=400,
        )
