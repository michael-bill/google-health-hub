"""An invitation stays in the browser. The agent only receives a public endpoint."""

import json
from html import escape

from .connection_pages import connection_page, text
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
    button.textContent = copied ? (ru ? 'Скопировано' : 'Copied')
      : (ru ? 'Текст выделен — скопируйте вручную' : 'Selected — copy manually');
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
  document.getElementById('accept').disabled = false;
} else {
  document.getElementById('missing').hidden = false;
}
"""

PROMPT = """
const promptField = document.getElementById('prompt');
for (const button of languages) {
  button.addEventListener('click', () => {
    promptField.value = promptField.dataset[button.dataset.lang];
  });
}
"""


def copy_field(title, value, key):
    return (
        f'<label>{title}<input readonly id="{key}" value="{escape(value, quote=True)}"></label>'
        f'<button type="button" class="secondary" data-copy="{key}">{text("Скопировать", "Copy")}</button>'
    )


def join_page(lang):
    body = (
        "<section><p>"
        + text(
            "Подключите своего ИИ-ассистента к Google Health. Вы сами выбираете права доступа.",
            "Connect your assistant to Google Health. You choose the permissions.",
        )
        + "</p><p>"
        + text(
            "Сервер шифрует токен Google и кеширует ответы. У администратора есть технический доступ к данным.",
            "The server encrypts the Google token and caches responses. The operator has technical access to data.",
        )
        + '</p><p id="missing" hidden>'
        + text("Откройте полную ссылку из приглашения.", "Open the full invitation link.")
        + '</p><form method="post"><input id="invite" type="hidden" name="invite">'
        + hidden("lang", lang)
        + '<button id="accept" class="cta" disabled>'
        + text("Настроить подключение", "Set up connection")
        + "</button></form></section>"
    )
    return connection_page(
        lang, "Приглашение в Google Health Hub", "Google Health Hub invitation", body, script=JOIN
    )


def connection_guide(lang: str, endpoint: str, token: str):
    prompts = {
        "ru": f"Подключи Google Health как удалённый MCP-сервер google_health по адресу {endpoint}. "
        "Помоги пройти вход через Google и проверь подключение через get_data_status.",
        "en": f"Connect Google Health as a remote MCP server named google_health at {endpoint}. "
        "Help me sign in with Google and verify the connection with get_data_status.",
    }
    cursor = json.dumps({"mcpServers": {"google_health": {"url": endpoint}}})
    body = (
        '<section class="guide"><h2>'
        + text("Codex или Claude Code", "Codex or Claude Code")
        + "</h2><p>"
        + text(
            "Скопируйте сообщение и отправьте его агенту.",
            "Copy this message into your agent chat.",
        )
        + '</p><textarea id="prompt" aria-label="MCP" readonly rows="5" '
        + f'data-en="{escape(prompts["en"])}" data-ru="{escape(prompts["ru"])}">{escape(prompts[lang])}</textarea>'
        + '<button type="button" class="cta" data-copy="prompt">'
        + text("Скопировать", "Copy")
        + "</button>"
        + "<small>"
        + text(
            "Ссылку-приглашение и код оставьте при себе.",
            "Keep the invitation link and code private.",
        )
        + '</small></section><section class="guide"><details><summary>'
        + text("ChatGPT, Cursor и ручная настройка", "ChatGPT, Cursor and manual setup")
        + "</summary><p>"
        + text(
            "Добавьте сервер в клиент, вставьте адрес и выберите OAuth. Остальные настройки оставьте как есть.",
            "Add a server in your client, paste the address and choose OAuth. Leave other settings at their defaults.",
        )
        + "</p>"
        + copy_field(text("Адрес сервера", "Server URL"), endpoint, "endpoint")
        + "<p>Cursor · <code>~/.cursor/mcp.json</code></p>"
        + copy_field(
            text("Пример для пустого файла", "Example for an empty file"), cursor, "cursor"
        )
        + '</details></section><section class="guide"><h2>'
        + text("Вход в Google", "Google sign-in")
        + "</h2><p>"
        + text(
            "В этом же браузере выберите нужные права, затем войдите в аккаунт Google с Fitbit. Вернитесь в чат.",
            "In this browser, choose permissions and sign in with the Google account linked to Fitbit. Return to your chat.",
        )
        + "</p><details><summary>"
        + text("Вход открылся в другом браузере?", "Sign-in opened in a different browser?")
        + "</summary><p>"
        + text(
            "Раскройте «Ввести код приглашения» на странице доступа и вставьте код. Не отправляйте его агенту.",
            "Select “Enter an invitation code” on the permissions page and paste this code. Never send it to the agent.",
        )
        + "</p>"
        + copy_field(text("Одноразовый код", "One-time code"), token, "code")
        + "</details></section>"
    )
    return connection_page(
        lang, "Подключите Google Health", "Connect Google Health", body, script=COPY + PROMPT
    )
