"""Consent for a single MCP client, before the Google account chooser."""

from html import escape
from urllib.parse import urlsplit

from .connection_pages import INVITE_COOKIE, badge, connection_page, icon, text
from .pages import hidden


def option(name: str, title: str, description: str) -> str:
    fixed = " checked disabled" if name == "read" else ""
    color = {"read": "blue", "create": "purple", "delete": "pink"}[name]
    return (
        f'<label class="option">{badge(name, color)}'
        f"<span><strong>{title}</strong><small>{description}</small></span>"
        f'<input type="checkbox" name="{name}" value="yes" autocomplete="off"{fixed}></label>'
    )


def consent_page(lang, client, callback, request_id, csrf, *, has_invite):
    host = escape(urlsplit(callback).hostname or "")
    read = option(
        "read",
        text("Читать данные · обязательно", "Read data · required"),
        text(
            "Активность, сон, показатели здоровья, питание, маршруты, профиль и настройки.",
            "Activity, sleep, health metrics, nutrition, routes, profile and settings.",
        ),
    )
    create = option(
        "create",
        text("Добавлять записи", "Add entries"),
        text(
            "Вес, процент жира, вода, еда, тренировки и сон.",
            "Weight, body fat, water, meals, workouts and sleep.",
        ),
    )
    delete = option(
        "delete",
        text("Удалять записи", "Delete entries"),
        text(
            "Только записи, добавленные через этот сервер. Каждую нужно подтвердить отдельно.",
            "Only entries added through this server. Each deletion requires confirmation.",
        ),
    )
    invitation = ""
    if has_invite:
        invitation = (
            '<label class="invite-option"><input type="checkbox" name="use_link" value="yes" checked>'
            + text(
                "Применить приглашение для нового аккаунта", "Use this invitation for a new account"
            )
            + "</label>"
        )
    body = (
        f'<div class="client card-title">{badge("mcp", "purple")}<div>'
        f"<strong><bdi>{escape(client)}</bdi></strong>"
        f"<small>{text('Адрес возврата', 'Return to')} · <bdi>{host}</bdi></small></div></div>"
        + '<form method="post" action="/oauth/consent">'
        + hidden("request", request_id)
        + hidden("csrf", csrf)
        + hidden("lang", lang)
        + f'<section class="options">{read}{create}{delete}</section>'
        + '<div class="instructions">'
        + text(
            "Уже входил в кабинет или подключал MCP? Выбери тот же аккаунт Google. Приглашение больше не нужно.",
            "Already connected? Choose the same Google account. No new invitation needed.",
        )
        + invitation
        + "<details><summary>"
        + text("Ввести код приглашения", "Enter an invitation code")
        + "</summary>"
        + "<label>"
        + text("Код для первого входа", "First-time invitation code")
        + '<input type="password" name="invite" autocomplete="off" maxlength="256"></label></details></div>'
        + '<button class="cta" type="submit">'
        + text("Продолжить с Google", "Continue with Google")
        + icon("arrow")
        + "</button></form>"
        + '<div class="fine">'
        + text(
            "Независимый MCP-сервер. Проверь приложение и адрес перед входом.",
            "Independent MCP server. Check the app and return address before signing in.",
        )
        + "<details><summary>"
        + text("Как используются данные", "How data is used")
        + "</summary>"
        + text(
            "Сервер шифрует токены Google, кеширует ответы и позволяет выгружать данные. "
            "Администратор имеет технический доступ. Добавление и удаление используют одно разрешение Google. "
            "Доступ зависит от твоего выбора. Для отмены закрой вкладку.",
            "The server encrypts Google tokens, caches responses and supports exports. "
            "The operator has technical access. Adding and deleting use the same Google permissions. "
            "The server enforces your choices separately. Close the tab to cancel.",
        )
        + f"<code>{escape(callback)}</code></details></div>"
    )
    return connection_page(lang, "Настрой доступ к MCP", "Choose permissions", body)


def connection_error(code: str, lang: str):
    help_text = text(
        "Начни подключение заново в приложении.", "Restart the connection from your app."
    )
    if code == "GOOGLE_CONSENT_NOT_GRANTED":
        help_text = text(
            "Вход отменён. Если входишь впервые, снова открой исходное приглашение.",
            "Sign-in cancelled. For first-time access, reopen the original invitation.",
        )
    elif code.startswith("INVITATION_") or code == "ACCOUNT_ALREADY_LINKED_LEAVE_INVITATION_EMPTY":
        help_text = text(
            "Начни вход заново. Если уже подключался, выбери тот же аккаунт Google и оставь код пустым. "
            "Для первого входа попроси новое приглашение.",
            "Restart sign-in. If you have connected before, use the same Google account and leave the code empty. "
            "For a first connection, ask for a new invitation.",
        )
    elif code == "GOOGLE_CONNECTION_REQUIRED":
        help_text = (
            text(
                "Выбери ранее подключённый аккаунт. Для первого входа открой ссылку от владельца сервера.",
                "Choose a linked account. For your first visit, open the invitation link from the server owner.",
            )
            + '<br><a class="link" href="/app/">'
            + text("Повторить вход", "Try again")
            + "</a>"
        )
    elif code == "GOOGLE_DASHBOARD_SCOPES_MISSING":
        help_text = text(
            "Открой приглашение заново и разреши чтение всех запрошенных категорий. Ссылка не использована.",
            "Reopen your invitation and allow all requested read categories. The link was not used.",
        )
    elif code == "OWNER_LOGIN_REQUIRED":
        help_text = (
            text(
                "Управлять приглашениями может только владелец сервера.",
                "Only the server owner can manage invitations.",
            )
            + '<br><a class="link" href="/admin">'
            + text("Сменить аккаунт", "Switch account")
            + "</a>"
        )
    elif code == "GOOGLE_SCOPES_MISSING_RECONNECT":
        help_text = text(
            "Начни вход заново и разреши Google доступ ко всем категориям чтения. Запись можно не разрешать.",
            "Restart sign-in and allow all read categories at Google. Write access is optional.",
        )
    response = connection_page(
        lang,
        "Не удалось подключиться",
        "Connection not completed",
        f"<p>{help_text}</p><small><code>{escape(code)}</code></small>",
        status=400,
    )
    if code == "INVITATION_EXPIRED_OR_USED":
        response.delete_cookie(INVITE_COOKIE, secure=True, httponly=True)
    return response
