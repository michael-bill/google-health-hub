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
    document.cookie = "LANG_COOKIE=" + lang + "; Path=/; Max-Age=31536000; SameSite=Lax; Secure";
    document.dispatchEvent(new Event('site-language-change'));
  };
}
""".replace("LANG_COOKIE", LANG_COOKIE)

HEADER_STYLE = """
header{letter-spacing:-.02em;font-size:17px}
.brand,.langs{display:flex;align-items:center}
.brand{gap:9px;font-weight:600}.brand b{font-weight:500;color:var(--muted)}
.langs{background:var(--surface-muted);border-radius:22px;padding:3px;gap:2px}
.langs button{padding:5px 12px;border:0;border-radius:20px;font-size:13px;font-weight:600;color:var(--muted);background:transparent}
.langs button[aria-pressed=true]{background:var(--surface);color:var(--accent);box-shadow:0 1px 3px #24283220}
.langs button:hover{color:var(--ink)}
@media(max-width:520px){header{font-size:15px;gap:5px}.langs button{padding:5px 9px}
.brand{gap:6px}.brand svg{width:27px}}
"""

# Keep the consent page free of third-party resources.
STYLE = """
main{--page-width:608px}
.option,.cta{display:flex;align-items:center}
main>p{margin:8px 0 16px}.client{font-size:17px;overflow-wrap:anywhere}
.host{font-size:14px;color:var(--muted);overflow-wrap:anywhere}.host bdi{font-weight:600}
.options{padding-block:3px}.option{min-height:84px;gap:16px;font-weight:400;padding:17px 0}
.option+.option{border-top:1px solid var(--border)}.option:not(:first-child){cursor:pointer}
.option strong{font-size:17px;font-weight:600;letter-spacing:-.01em}.option small{margin-top:3px;color:var(--muted)}
.glyph{width:44px;height:44px;display:grid;place-items:center;flex:none;border-radius:50%;background:var(--surface-muted);color:#445572}
.glyph.create{background:var(--blue-soft);color:#355694}.glyph.delete{background:var(--lavender-soft);color:#624698}
.option>span:nth-child(2){flex:1}
.option input,.invite-option input{flex:none;min-height:0;width:21px;height:21px;margin:0;padding:0;accent-color:var(--accent);cursor:pointer}
.option input:disabled{cursor:default}
.instructions{font-size:14px;color:var(--muted);margin:16px 2px 20px}
.instructions summary{font-weight:600;color:var(--ink)}.instructions details{margin-top:10px}
.instructions label{margin:10px 0}.invite-option{font-size:15px;align-items:center;color:var(--ink)}
.cta{width:100%;min-height:54px;border-radius:40px;justify-content:center;gap:12px;font-weight:600}
.fine{font-size:13px;color:var(--muted);text-align:center;margin:14px 12px}
.fine summary{color:var(--ink)}.fine code{font-size:12px;display:block;margin:8px 0}
@media(max-width:520px){.client{font-size:16px}
 .option{gap:11px;padding:15px 0}.option strong{font-size:16px}
.glyph{width:36px;height:36px}.glyph svg{width:21px}.option small{font-size:13px}}
"""

MARK = """<svg aria-hidden="true" width="32" height="32" viewBox="0 0 32 32" fill="none">
<rect width="32" height="32" rx="11" fill="#465a87"/>
<path d="M5 17h6l3-9 4 16 3-7h6" stroke="#f1f4ff" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/>
</svg>"""


def connection_page(lang: str, title_ru: str, title_en: str, body: str, *, status=200, script=""):
    return localized_page(lang, title_ru, title_en, body, status=status, script=script, style=STYLE)


def localized_page(
    lang: str, title_ru: str, title_en: str, body: str, *, status=200, script="", style=""
):
    switch = "".join(
        f'<button type="button" data-lang="{code}" aria-pressed="{str(lang == code).lower()}" '
        f'aria-label="{label}">{code.upper()}</button>'
        for code, label in (("ru", "Русский"), ("en", "English"))
    )
    header = (
        f'<header><div class="brand">{MARK}Google Health <b>MCP</b></div>'
        f'<div class="langs" role="group" aria-label="Язык / Language">{switch}</div></header>'
        f"<h1>{text(title_ru, title_en)}</h1>"
    )
    return page(
        title_ru if lang == "ru" else title_en,
        body,
        status,
        script=SWITCH_LANGUAGE + script,
        lang=lang,
        header=header,
        style=HEADER_STYLE + style,
    )
