"""Owner-only invitation management, independent of MCP bearer tokens."""

import html
import json
import re
import secrets
import time
from datetime import UTC, datetime

from starlette.requests import Request
from starlette.responses import RedirectResponse
from starlette.routing import Route

from .errors import HealthError
from .pages import SECURE_HEADERS, page
from .store import digest

ADMIN_COOKIE = "__Host-health-admin"
INVITE_COOKIE = "__Host-health-invite"
LIFETIMES = {"15": "15 минут", "60": "1 час", "1440": "24 часа"}
COPY = """
document.querySelectorAll('[data-copy]').forEach(button => {
  button.onclick = async () => {
    const field = document.getElementById(button.dataset.copy);
    try {
      await navigator.clipboard.writeText(field.value);
      button.textContent = 'Скопировано';
    } catch { field.select(); }
  };
});
"""
JOIN = """
const token = location.hash.slice(1);
history.replaceState(null, '', location.pathname);
if (/^gh_[a-zA-Z0-9_-]{43}$/.test(token)) {
  document.getElementById('invite').value = token;
  document.getElementById('accept').disabled = false;
} else {
  document.getElementById('message').textContent = 'Откройте полную ссылку из приглашения ещё раз.';
}
"""


def hidden(name, value):
    return f'<input type="hidden" name="{name}" value="{html.escape(value, quote=True)}">'


def copy_field(title, value, key):
    return (
        f'<label>{title}<input readonly id="{key}" value="{html.escape(value, quote=True)}"></label>'
        f'<button type="button" class="secondary" data-copy="{key}">Скопировать</button>'
    )


def when(ts):
    return datetime.fromtimestamp(ts, UTC).strftime("%d.%m.%Y %H:%M UTC")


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
        if request.method == "GET":
            if self.authenticated(session):
                return self.render(session)
            return page(
                "Управление доступом",
                "<section><p>Войдите через Google с аккаунтом владельца сервера. "
                "Для проверки аккаунта нужен доступ к профилю Google Health.</p>"
                '<form method="post"><button name="action" value="login">Войти через Google</button></form></section>',
                lang="ru",
            )
        if request.headers.get("origin") != self.provider.origin:
            return self.denied()
        form = await request.form()
        action = form.get("action")
        if action == "login":
            return self.provider.start_admin_login()
        if not self.authenticated(session) or not secrets.compare_digest(
            session_csrf(session).encode(), str(form.get("csrf", "")).encode()
        ):
            return self.denied()
        if action == "create":
            label = str(form.get("label", "")).strip()
            minutes = str(form.get("minutes", ""))
            if not 1 <= len(label) <= 64 or not label.isprintable() or minutes not in LIFETIMES:
                return self.render(
                    session, error="Укажите имя до 64 символов и выберите срок действия."
                )
            token = "gh_" + secrets.token_urlsafe(32)
            now = time.time()
            expires = now + int(minutes) * 60
            with self.store.connect() as db:
                db.execute(
                    "INSERT INTO invitations(id,token_hash,label,created_at,expires_at) VALUES(?,?,?,?,?)",
                    (secrets.token_hex(16), digest(token), label, now, expires),
                )
            return self.render(session, token=token)
        redirect = RedirectResponse("/admin", 303, headers=SECURE_HEADERS)
        with self.store.connect() as db:
            if action == "logout":
                db.execute("DELETE FROM admin_sessions WHERE hash=?", (digest(session),))
                redirect.delete_cookie(ADMIN_COOKIE, secure=True, httponly=True)
                return redirect
            if action not in ("revoke", "disable"):
                return self.denied()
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
                return self.denied()
            if row["member"]:
                db.execute("UPDATE users SET enabled=0 WHERE id=?", (row["member"],))
                self.repository.disconnect(db, row["member"])
            db.execute("UPDATE invitations SET revoked_at=? WHERE id=?", (time.time(), form["id"]))
        return redirect

    @staticmethod
    def denied():
        return page(
            "Действие недоступно",
            '<p><a href="/admin">Вернуться к приглашениям</a></p>',
            403,
            lang="ru",
        )

    def render(self, session, token="", error=""):
        csrf = hidden("csrf", session_csrf(session))
        with self.store.connect() as db:
            rows = db.execute(
                "SELECT i.id, i.label, i.member, i.revoked_at, i.used_at, i.expires_at, u.enabled "
                "FROM invitations i LEFT JOIN users u ON u.id=i.member "
                "ORDER BY i.created_at DESC"
            ).fetchall()
        parts = [
            '<div class="line"><p class="muted">Доступ друзей к своим данным</p>'
            f'<form method="post">{csrf}<button class="secondary" name="action" value="logout">Выйти</button></form></div>'
        ]
        if token:
            parts.append(
                '<section class="ok"><strong>Одноразовая ссылка готова</strong>'
                "<p>Отправьте её лично. Ссылка показывается только сейчас. "
                "Её сможет использовать первый вошедший по ней пользователь.</p>"
                + copy_field("Ссылка", self.provider.origin + "/join#" + token, "link")
                + "</section>"
            )
        else:
            parts.append(
                f'<form method="post">{csrf}<fieldset>'
                '<label>Имя друга<input name="label" placeholder="Например, Саша" required maxlength="64"></label>'
                '<label>Срок действия<select name="minutes">'
                + "".join(
                    f'<option value="{m}" {"selected" if m == "60" else ""}>{v}</option>'
                    for m, v in LIFETIMES.items()
                )
                + '</select></label><button name="action" value="create">Создать приглашение</button></fieldset></form>'
            )
        if error:
            parts.append(f'<p role="alert">{html.escape(error)}</p>')
        if token:
            parts.append('<a href="/admin">Создать ещё одно приглашение</a>')
        parts.append(
            "<h2>Приглашения и доступ</h2><small>Срок ссылки ограничивает только первый вход. "
            "После подключения доступ сохраняется, пока его не отключат.</small>"
        )
        if not rows:
            parts.append("<section>Пока нет приглашений</section>")
        for row in rows:
            parts.append(self.card(row, csrf))
        return page("Приглашения", "".join(parts), script=COPY, lang="ru")

    @staticmethod
    def card(row, csrf):
        action = ""
        if row["revoked_at"] or row["enabled"] == 0:
            status = "Доступ отключён" if row["member"] else "Ссылка отозвана"
        elif row["member"]:
            status = "Подключён · " + when(row["used_at"])
            action, button = "disable", "Отключить доступ"
        elif row["expires_at"] <= time.time():
            status = "Срок ссылки истёк"
        else:
            status = "Ждёт входа до " + when(row["expires_at"])
            action, button = "revoke", "Отозвать ссылку"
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
            return page(
                "Приглашение в Google Health MCP",
                '<section><p id="message">Подключите свой аккаунт Google Health к своему помощнику. '
                "Сервер хранит токен Google в зашифрованном виде и кеширует ответы. "
                "Администратор сервера имеет технический доступ к данным.</p>"
                '<form method="post"><input id="invite" type="hidden" name="invite">'
                '<button id="accept" disabled>Настроить подключение</button></form></section>',
                script=JOIN,
                lang="ru",
            )
        if request.headers.get("origin") != self.provider.origin:
            return self.denied()
        token = str((await request.form()).get("invite", ""))
        if not re.fullmatch(r"gh_[a-zA-Z0-9_-]{43}", token):
            return self.invalid()
        try:
            self.repository.invitation(token)
        except HealthError:
            return self.invalid()
        response = page(
            "Подключите свой клиент",
            "<section><p>1. Добавьте удалённый MCP-сервер в настройках своего клиента.</p>"
            + copy_field("Адрес MCP", self.provider.resource, "endpoint")
            + "<details><summary>Настройка Cursor</summary>"
            + "<p>Добавьте сервер в <code>~/.cursor/mcp.json</code>. Сохраните остальные подключения.</p>"
            + copy_field(
                "Пример для пустого файла",
                json.dumps({"mcpServers": {"google_health": {"url": self.provider.resource}}}),
                "cursor",
            )
            + "</details>"
            + "<p>2. Запустите вход через OAuth. Откройте страницу входа в этом же браузере. "
            "Оставьте Invitation key пустым и выберите Google-аккаунт с Fitbit.</p>"
            "<p>3. Подтвердите доступ и вернитесь к своему помощнику. Для проверки попросите вызвать get_data_status.</p>"
            "<details><summary>Вход открылся в другом браузере?</summary>"
            "<p>Вставьте код только в поле Invitation key на странице этого сервера. Не отправляйте его в чат.</p>"
            + copy_field("Одноразовый код", token, "code")
            + "</details></section>",
            script=COPY,
            lang="ru",
        )
        response.set_cookie(
            INVITE_COOKIE, token, secure=True, httponly=True, samesite="lax", max_age=86400
        )
        return response

    @staticmethod
    def invalid():
        return page(
            "Ссылка недействительна",
            "<p>Попросите владельца прислать новое приглашение.</p>",
            400,
            lang="ru",
        )
