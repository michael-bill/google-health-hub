"""Shared, self-contained UI for invitation and authorization pages."""

from html import escape

from starlette.requests import Request

from .pages import page

LANG_COOKIE = "__Host-health-language"
INVITE_COOKIE = "__Host-health-invite"


def language(request: Request, choice=None) -> str:
    for value in (choice, request.cookies.get(LANG_COOKIE)):
        if value in ("ru", "en"):
            return value
    best, quality = "en", 0.0
    for part in request.headers.get("accept-language", "").lower().split(","):
        tag, _, weight = part.strip().partition(";")
        primary = tag.strip().split("-")[0]
        if primary not in ("ru", "en"):
            continue
        try:
            score = float(weight.strip().removeprefix("q=")) if weight else 1.0
        except ValueError:
            continue
        if quality < score <= 1:
            best, quality = primary, score
    return best


def text(ru: str, en: str) -> str:
    return f'<span lang="ru">{escape(ru)}</span><span lang="en">{escape(en)}</span>'


def localized_attr(name: str, lang: str, ru: str, en: str) -> str:
    values = {"ru": escape(ru), "en": escape(en)}
    return (
        f'{name}="{values[lang]}" data-{name}-ru="{values["ru"]}" data-{name}-en="{values["en"]}"'
    )


SWITCH_LANGUAGE = """
const languages = document.querySelectorAll('[data-lang]');
for (const button of languages) {
  button.onclick = () => {
    const lang = button.dataset.lang;
    document.documentElement.lang = lang;
    for (const other of languages) other.setAttribute('aria-pressed', other === button);
    for (const field of document.querySelectorAll('input[name=lang]')) field.value = lang;
    for (const attribute of ['label', 'placeholder', 'aria-label']) {
      for (const field of document.querySelectorAll('[data-' + attribute + '-ru]')) {
        const label = field.getAttribute('data-' + attribute + '-' + lang);
        field.setAttribute(attribute, label);
        if (field.tagName === 'OPTION') field.textContent = label;
      }
    }
    document.title = document.querySelector('h1 [lang=' + lang + ']').textContent;
    try { localStorage.setItem("health-hub-language", lang); } catch {}
    document.cookie = "LANG_COOKIE=" + lang + "; Path=/; Max-Age=31536000; SameSite=Lax; Secure";
    document.dispatchEvent(new Event('site-language-change'));
  };
}
""".replace("LANG_COOKIE", LANG_COOKIE)

# Inline SVGs and styles keep private pages independent of third-party resources.
ICONS = {
    "activity": "M2 12h4l3-9 5 18 3-9h5",
    "arrow": "M4 12h16m-7-7 7 7-7 7",
    "check": "m5 12 4 4L19 6",
    "copy": "M9 8h10a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H9a2 2 0 0 1-2-2V10a2 2 0 0 1 2-2ZM16 5V4a2 2 0 0 0-2-2H5a2 2 0 0 0-2 2v10a2 2 0 0 0 2 2",
    "invite": "M14 8a4 4 0 1 1-8 0 4 4 0 0 1 8 0ZM2 21v-2a5 5 0 0 1 5-5h6a5 5 0 0 1 5 5v2m1-15v6m-3-3h6",
    "mcp": "m7 7-5 5 5 5m10-10 5 5-5 5M14 4l-4 16",
    "shield": "m12 2 8 3v6q0 7-8 11-8-4-8-11V5Zm-4 10 3 3 5-6",
    "read": "M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12ZM15 12a3 3 0 1 1-6 0 3 3 0 0 1 6 0",
    "create": "M12 5v14M5 12h14",
    "delete": "M4 6h16M9 6V3h6v3M6 6l1 14h10l1-14M10 10v6m4-6v6",
    "chart": "M4 21V10m8 11V3m8 18v-7",
    "exit": "M10 4H4v16h6m-1-8h13m-5-5 5 5-5 5",
    "key": "M14 11a5 5 0 1 0-4-4L2 15v6h6v-3h3v-3l3-4ZM16 7h.01",
    "alert": "M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0ZM12 7v6m0 4h.01",
}


def icon(name: str, size=20):
    return (
        f'<svg aria-hidden="true" width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" '
        'stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">'
        f'<path d="{ICONS[name]}"/></svg>'
    )


def badge(name: str, color="blue"):
    return f'<span class="glyph {color}">{icon(name, 23)}</span>'


def connection_page(lang: str, title_ru: str, title_en: str, body: str, *, status=200, script=""):
    return localized_page(lang, title_ru, title_en, body, status=status, script=script)


def localized_page(
    lang: str,
    title_ru: str,
    title_en: str,
    body: str,
    *,
    status=200,
    script="",
    style="",
    layout="standard",
    navigation="",
):
    switch = "".join(
        f'<button type="button" data-lang="{code}" aria-pressed="{str(lang == code).lower()}" '
        f'aria-label="{label}">{code.upper()}</button>'
        for code, label in (("ru", "Русский"), ("en", "English"))
    )
    header = (
        '<header><div class="topbar">'
        f'<a class="brand" href="/"><span>{icon("activity", 25)}</span><div>Google Health <b>Hub</b></div></a>'
        f'{navigation}<div class="langs" role="group" aria-label="Язык / Language">{switch}</div>'
        "</div></header>"
    )
    if layout != "home":
        title = f"<h1>{text(title_ru, title_en)}</h1>"
        if status >= 400:
            body = f'<section class="error">{badge("alert", "pink")}{title}{body}</section>'
        else:
            body = title + body
    site = "https://michael-bill.github.io/google-health-hub/"
    footer = (
        f'<footer><a href="{site}" rel="noreferrer" target="_blank">{text("О проекте", "About")}</a>'
        f'<a href="{site}privacy.html" rel="noreferrer" target="_blank">{text("Конфиденциальность", "Privacy")}</a>'
        f'<a href="{site}terms.html" rel="noreferrer" target="_blank">{text("Условия", "Terms")}</a></footer>'
    )
    return page(
        title_ru if lang == "ru" else title_en,
        body,
        status,
        script=SWITCH_LANGUAGE + script,
        lang=lang,
        header=header,
        style=style,
        layout=layout,
        footer=footer,
    )
