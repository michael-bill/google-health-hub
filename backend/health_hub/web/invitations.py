"""Invitation handoff and a public MCP setup guide."""

import json
from html import escape

from .connection_pages import badge, connection_page, icon, text
from .pages import hidden

COPY = """
document.querySelectorAll('[data-copy]').forEach(button => {
  const label = button.innerHTML;
  let reset;
  const restore = () => { button.innerHTML = label; };
  document.addEventListener('site-language-change', restore);
  button.onclick = async () => {
    const field = document.getElementById(button.dataset.copy);
    let copied = false;
    try {
      await navigator.clipboard.writeText(field.value);
      copied = true;
    } catch {
      field.focus();
      field.select();
    }
    const ru = document.documentElement.lang === 'ru';
    button.textContent = copied ? (ru ? 'Готово' : 'Copied')
      : (ru ? 'Скопируй вручную' : 'Copy manually');
    clearTimeout(reset);
    reset = setTimeout(restore, 2000);
  };
});
"""

JOIN = """
const token = location.hash.slice(1);
history.replaceState(null, '', location.pathname);
if (/^gh_[a-zA-Z0-9_-]{43}$/.test(token)) {
  document.getElementById('invite').value = token;
  document.getElementById('manual').hidden = true;
}
"""

PROMPT = """
const promptField = document.getElementById('prompt');
document.addEventListener('site-language-change', () => {
  promptField.value = promptField.dataset[document.documentElement.lang];
});
"""


def copy_field(title, value, key):
    return (
        f'<div class="copy-field"><label for="{key}">{title}</label>'
        f'<div><input readonly id="{key}" value="{escape(value, quote=True)}">'
        f'<button type="button" class="copy" aria-live="polite" data-copy="{key}">'
        f"{icon('copy', 17)}{text('Скопировать', 'Copy')}</button></div></div>"
    )


def join_page(lang, *, web):
    web_option = ""
    if web:
        web_option = (
            f'<div class="choice">{badge("activity")}<h2>{text("Личный кабинет", "Personal dashboard")}</h2>'
            "<p>"
            + text(
                "Кабинет покажет активность, сон, питание и показатели здоровья. "
                "При входе разреши чтение этих данных и профиля.",
                "Explore activity, workouts, sleep, nutrition and health metrics. "
                "Allow Google Health Hub to read those categories and your profile.",
            )
            + "</p>"
            '<button class="cta" name="action" value="web">'
            + text("Войти через Google", "Sign in with Google")
            + icon("arrow")
            + "</button></div>"
        )
    mcp_class = "secondary" if web else ""
    body = (
        '<p class="lead">'
        + text(
            "Используй аккаунт Google, к которому привязан Fitbit.",
            "Choose the Google account linked to Fitbit.",
        )
        + '</p><form method="post" action="/join">'
        + hidden("lang", lang)
        + '<label id="manual">'
        + text("Одноразовый код", "One-time code")
        + '<input id="invite" type="password" name="invite" pattern="gh_[a-zA-Z0-9_\\-]{43}" '
        'required autocomplete="off" maxlength="46" placeholder="gh_…">'
        "<small>"
        + text(
            "Код находится после # в ссылке от владельца сервера.",
            "Use the code after # in the invitation link from the server owner.",
        )
        + "</small></label>"
        '<section class="choices">'
        + web_option
        + f'<div class="choice">{badge("mcp", "purple")}<h2>{text("ИИ-ассистент", "AI assistant")}</h2>'
        "<p>"
        + text(
            "Подключи ChatGPT, Codex или другой клиент. Права выберешь перед входом.",
            "Connect ChatGPT, Codex or another client. Choose permissions before signing in.",
        )
        + f'</p><button class="cta {mcp_class}" name="action" value="mcp">'
        + text("Настроить MCP", "Set up MCP")
        + icon("arrow")
        + "</button></div></section></form>"
        f'<div class="notice">{icon("shield")}<small>'
        + text(
            "Сервер хранит зашифрованный токен Google и кеширует ответы. У владельца сервера есть технический доступ к данным.",
            "The server stores an encrypted Google token and caches responses. The server operator has technical access to the data.",
        )
        + "</small></div>"
    )
    return connection_page(
        lang, "Приглашение в Google Health Hub", "Google Health Hub invitation", body, script=JOIN
    )


def connection_guide(lang: str, endpoint: str, token: str = ""):
    prompts = {
        "ru": f"Подключи Google Health как удалённый MCP-сервер google_health по адресу {endpoint}. "
        "Помоги пройти вход через Google и проверь подключение через get_data_status.",
        "en": f"Connect Google Health as a remote MCP server named google_health at {endpoint}. "
        "Help me sign in with Google and verify the connection with get_data_status.",
    }
    cursor = json.dumps({"mcpServers": {"google_health": {"url": endpoint}}})
    if token:
        intro = (
            f'<div class="notice success">{icon("check")}<div>'
            + text(
                "Приглашение принято в этом браузере. Заверши вход до истечения ссылки.",
                "Invitation saved in this browser. Sign in before the link expires.",
            )
            + "</div></div>"
        )
        code = (
            "<details><summary>"
            + text("Вход открылся в другом браузере?", "Sign-in opened in another browser?")
            + "</summary><p>"
            + text(
                "На странице доступа раскрой «Ввести код приглашения» и вставь этот код. Не отправляй его ассистенту.",
                "On the permissions page, select “Enter an invitation code” and paste this code. Keep it out of assistant chats.",
            )
            + "</p>"
            + copy_field(text("Одноразовый код", "One-time code"), token, "code")
            + "</details>"
        )
    else:
        intro = (
            '<p class="lead">'
            + text(
                "Выбери свой клиент и подключи к нему Google Health. Для первого входа понадобится приглашение владельца.",
                "Choose a client and connect Google Health. Ask the owner for an invitation before your first sign-in.",
            )
            + "</p>"
        )
        code = ""
    body = (
        intro
        + '<section class="guide"><div class="card-title">'
        + badge("mcp", "purple")
        + "<h2>"
        + text("Добавь сервер", "Add the server")
        + "</h2></div>"
        + copy_field(text("Адрес сервера", "Server URL"), endpoint, "endpoint")
        + "<details open><summary>ChatGPT</summary><p>"
        + text(
            "В настройках приложений создай подключение MCP. Вставь адрес сервера и выбери OAuth. Дополнительные поля можно оставить пустыми.",
            "In app settings, create an MCP connection. Paste the server URL and choose OAuth. Leave optional fields blank.",
        )
        + "</p></details>"
        "<details><summary>Codex "
        + text("или", "or")
        + " Claude Code</summary><p>"
        + text(
            "Скопируй сообщение и отправь его агенту.", "Copy this message into your agent chat."
        )
        + '</p><textarea id="prompt" aria-label="MCP" readonly rows="4" '
        + f'data-en="{escape(prompts["en"])}" data-ru="{escape(prompts["ru"])}">{escape(prompts[lang])}</textarea>'
        + '<button type="button" class="secondary" data-copy="prompt">'
        + icon("copy", 17)
        + text("Скопировать сообщение", "Copy message")
        + "</button>"
        + "<small>"
        + text(
            "Не отправляй агенту ссылку или код приглашения.",
            "Keep the invitation link and code private.",
        )
        + "</small></details>"
        "<details><summary>Cursor</summary><p><code>~/.cursor/mcp.json</code></p>"
        + copy_field(
            text("Пример для пустого файла", "Example for an empty file"), cursor, "cursor"
        )
        + '</details></section><section class="guide"><div class="card-title">'
        + badge("shield", "mint")
        + "<h2>"
        + text("Выбери права", "Choose permissions")
        + "</h2></div>"
        "<p>"
        + text(
            "Проверь название клиента и адрес возврата. Чтение обязательно, добавление и удаление записей можно разрешить по отдельности. Войди через Google с аккаунтом Fitbit.",
            "Check the client and return address. Reading is required. Adding and deleting are optional. Sign in with the Google account linked to Fitbit.",
        )
        + "</p>"
        + code
        + '<p class="note">'
        + text(
            "После входа попроси ассистента проверить подключение через ",
            "After sign-in, ask the assistant to check the connection with ",
        )
        + "<code>get_data_status</code>.</p></section>"
    )
    return connection_page(lang, "Подключить MCP", "Connect MCP", body, script=COPY + PROMPT)
