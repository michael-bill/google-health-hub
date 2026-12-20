"""Public entry points on a private installation."""

from .connection_pages import badge, icon, localized_page, text
from .invitations import COPY, copy_field

# Abstract illustration. No sample numbers or private data on the public landing page.
ILLUSTRATION = """
<svg class="orbit" aria-hidden="true" viewBox="0 0 342 239" fill="none">
  <g stroke-width="16" stroke-linecap="round" transform="translate(168 119)">
    <circle r="98" stroke="#fff" opacity=".8"/>
    <circle r="74" stroke="#fff" opacity=".8"/>
    <circle r="50" stroke="#fff" opacity=".8"/>
    <circle r="98" stroke="#4874e3" pathLength="100" stroke-dasharray="75 25" transform="rotate(-118)"/>
    <circle r="74" stroke="#9180ed" pathLength="100" stroke-dasharray="67 33" transform="rotate(65)"/>
    <circle r="50" stroke="#39ab92" pathLength="100" stroke-dasharray="56 44" transform="rotate(-70)"/>
  </g>
  <g stroke-width="5" stroke-linecap="round" stroke-linejoin="round">
    <path d="M140 119h13l9-21 12 42 9-21h13" stroke="#365cca"/>
    <rect x="15" y="127" width="87" height="70" rx="23" fill="white"/>
    <path d="M37 178v-16m14 16v-29m14 29v-22m14 22v-35" stroke="#577fe7" stroke-width="8"/>
    <rect x="245" y="33" width="73" height="68" rx="23" fill="white"/>
    <path d="M281 47a21 21 0 1 0 20 26 19 19 0 0 1-20-26" fill="#9075e1"/>
    <path d="M296 47v9m-4-4h8" stroke="#9075e1" stroke-width="3"/>
  </g>
</svg>"""


def home_page(lang, resource, *, web, admin):
    if web:
        title_ru, title_en = "Твои показатели", "Your health dashboard"
        description = text(
            "Следи за сном, активностью и пульсом. Сравнивай дни на графиках и смотри историю тренировок.",
            "Track sleep, activity and heart rate. Compare days on a chart and explore past workouts.",
        )
        action = text("Открыть кабинет", "Open dashboard")
        hero = (
            f'<section class="hero"><div><h1>{text(title_ru, title_en)}</h1><p>{description}</p>'
            f'<a class="button" href="/app/">{action}{icon("arrow")}</a></div>{ILLUSTRATION}</section>'
        )
    else:
        title_ru, title_en = "Подключить Google Health", "Connect Google Health"
        hero = f"<h1>{text(title_ru, title_en)}</h1>"
    mcp = (
        f'<section class="tile">{badge("mcp", "purple")}<h2>{text("Подключить MCP", "Connect MCP")}</h2>'
        "<p>"
        + text(
            "Добавь Google Health в ChatGPT, Codex или другой клиент. В настройках выбери OAuth.",
            "Add Google Health to ChatGPT, Codex or another client. Choose OAuth in its settings.",
        )
        + "</p>"
        + copy_field(text("Адрес сервера", "Server URL"), resource, "endpoint")
        + f'<a class="link" href="/connect">{text("Инструкция по подключению", "Setup instructions")}{icon("arrow", 17)}</a></section>'
    )
    start = (
        f'<section class="tile">{badge("invite", "mint")}<h2>{text("Первый вход", "First visit")}</h2>'
        "<p>"
        + text(
            "Попроси владельца сервера прислать одноразовую ссылку. Открой её и выбери свой аккаунт Google с Fitbit.",
            "Ask the server owner for a one-time invitation. Open it and choose the Google account linked to Fitbit.",
        )
        + "</p>"
    )
    if web:
        start += (
            '<p class="note">'
            + text(
                "Для входа в кабинет достаточно приглашения. ИИ-ассистента можно подключить позже.",
                "The dashboard works on its own. You can connect an AI assistant later.",
            )
            + "</p>"
        )
    start += f'<a class="link" href="/join">{text("У меня есть код", "I have a code")}{icon("arrow", 17)}</a></section>'
    cards = f'<div class="tiles">{mcp}{start}</div>' if admin else mcp
    admin_link = (
        f'<a class="owner" href="/admin">{icon("shield", 18)}{text("Управление доступом", "Manage access")}</a>'
        if admin
        else ""
    )
    return localized_page(
        lang, title_ru, title_en, hero + cards, layout="home", navigation=admin_link, script=COPY
    )
