"""Consent for a single MCP client, before the Google account chooser."""

from html import escape
from urllib.parse import urlsplit

from .connection_pages import INVITE_COOKIE, connection_page, text
from .pages import hidden

ICONS = {
    "read": "M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12ZM15 12a3 3 0 1 1-6 0 3 3 0 0 1 6 0",
    "create": "M12 5v14M5 12h14",
    "delete": "M4 6h16M9 6V3h6v3M6 6l1 14h10l1-14M10 10v6m4-6v6",
}


def option(name: str, title: str, description: str) -> str:
    fixed = " checked disabled" if name == "read" else ""
    return (
        f'<label class="option"><span class="glyph {name}">'
        '<svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
        'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
        f'<path d="{ICONS[name]}"/></svg></span>'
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
        f'<p class="client"><strong><bdi>{escape(client)}</bdi></strong> '
        + text(
            "получит выбранные права в Google Health.",
            "will get the permissions you select in Google Health.",
        )
        + f'<br><span class="host">{text("Адрес возврата", "Return to")} · <bdi>{host}</bdi></span></p>'
        + '<form method="post" action="/oauth/consent">'
        + hidden("request", request_id)
        + hidden("csrf", csrf)
        + hidden("lang", lang)
        + f'<section class="options">{read}{create}{delete}</section>'
        + '<div class="instructions">'
        + text(
            "Выберите тот же аккаунт Google, если уже подключались. Новое приглашение не нужно.",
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
        + '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
        'stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
        '<path d="M4 12h16m-7-7 7 7-7 7"/></svg></button></form>'
        + '<div class="fine">'
        + text(
            "Независимый MCP-сервер. Проверьте приложение и адрес перед входом.",
            "Independent MCP server. Check the app and return address before signing in.",
        )
        + "<details><summary>"
        + text("Как используются данные", "How data is used")
        + "</summary>"
        + text(
            "Сервер шифрует токены Google, кеширует ответы и позволяет выгружать данные. "
            "Администратор имеет технический доступ. Добавление и удаление используют одно разрешение Google. "
            "Сервер ограничивает действия вашим выбором. Для отмены закройте вкладку.",
            "The server encrypts Google tokens, caches responses and supports exports. "
            "The operator has technical access. Adding and deleting use the same Google permissions. "
            "The server enforces your choices separately. Close the tab to cancel.",
        )
        + f"<code>{escape(callback)}</code></details></div>"
    )
    return connection_page(lang, "Настройте доступ", "Choose permissions", body)


def connection_error(code: str, lang: str):
    help_text = text(
        "Начните подключение заново в приложении.", "Restart the connection from your app."
    )
    if code.startswith("INVITATION_") or code == "ACCOUNT_ALREADY_LINKED_LEAVE_INVITATION_EMPTY":
        help_text = text(
            "Начните вход заново. Если уже подключались, выберите тот же аккаунт Google и оставьте код пустым. "
            "Для первого входа попросите новое приглашение.",
            "Restart sign-in. If you have connected before, use the same Google account and leave the code empty. "
            "For a first connection, ask for a new invitation.",
        )
    elif code == "GOOGLE_CONNECTION_REQUIRED":
        help_text = (
            text(
                "Войдите с аккаунтом, который уже подключён к этому серверу через MCP.",
                "Sign in with the Google account already linked to this server through MCP.",
            )
            + '<p><a href="/app/">'
            + text("Повторить вход", "Try again")
            + "</a></p>"
        )
    elif code == "GOOGLE_SCOPES_MISSING_RECONNECT":
        help_text = text(
            "Начните вход заново и разрешите Google доступ ко всем категориям чтения. Запись можно не разрешать.",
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
