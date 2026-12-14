"""Private browser pages shared by OAuth and the invitation manager."""

import html
import secrets

from starlette.responses import HTMLResponse

SECURE_HEADERS = {
    "Cache-Control": "no-store",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": (
        "default-src 'none'; style-src 'unsafe-inline'; form-action 'self' https://accounts.google.com; "
        "frame-ancestors 'none'; base-uri 'none'"
    ),
}

STYLE = """
:root {
    color-scheme: light;
    --background: #f7f8fb;
    --surface: #fff;
    --surface-muted: #f0f2f7;
    --ink: #242832;
    --muted: #555d6b;
    --border: #e0e3ec;
    --accent: #00675f;
    --accent-hover: #00524c;
    --focus: #435eb2;
    --blue-soft: #e7efff;
    --lavender-soft: #f0eafe;
    --peach-soft: #ffede5;
    --card-radius: 24px;
}
* { box-sizing: border-box }
html[lang=ru] [lang=en], html[lang=en] [lang=ru] { display: none }
body {
    margin: 0;
    background: var(--background);
    color: var(--ink);
    font: 16px/1.5 system-ui, sans-serif;
}
main { width: min(100% - 32px, var(--page-width, 690px)); margin: clamp(20px, 5vh, 60px) auto 36px }
header, article, .line { display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap }
header { margin-bottom: 28px }
section, article, fieldset {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: var(--card-radius);
    padding: 20px 24px;
    margin: 14px 0;
}
fieldset { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 16px; align-items: end }
fieldset button { grid-column: 1 / -1 }
input, select { min-height: 48px }
h1, h2 { line-height: 1.15; letter-spacing: -.03em }
h1 { font-size: clamp(28px, 6vw, 36px); font-weight: 580; margin: 12px 0 }
h2 { font-size: 21px; margin: 32px 0 12px }
p { margin: 12px 0 }
small, .muted { color: var(--muted) }
small { display: block; font-size: 14px }
label { font-weight: 550; display: block }
input, button, select, textarea { font: inherit; padding: 11px 14px; border: 1px solid var(--border); border-radius: 12px }
summary { cursor: pointer }
details { margin-top: 16px }
input[readonly] { margin-bottom: 8px }
input, textarea, select {
    min-width: 0;
    width: 100%;
    margin-top: 5px;
    background: var(--surface);
    color: var(--ink);
}
textarea, input[readonly], code { overflow-wrap: anywhere; font: 14px/1.5 ui-monospace, monospace }
button {
    color: #fff;
    background: var(--accent);
    font-weight: 600;
    cursor: pointer;
    border-color: transparent;
    border-radius: 40px;
}
button:hover { background: var(--accent-hover) }
button:disabled { opacity: .5; cursor: default }
button.secondary { color: var(--ink); background: transparent; border-color: var(--border); font-size: 14px; padding: 7px 12px }
button.secondary:hover { background: var(--surface-muted) }
button.danger { color: #9c3938 }
:focus-visible { outline: 3px solid var(--focus); outline-offset: 3px }
strong { overflow-wrap: anywhere }
article div { flex: 1; min-width: 135px }
.ok { background: var(--blue-soft) }
a { color: #355694 }
.guide h2, .guide details:first-child { margin-top: 0 }
.guide summary { font-weight: 600 }
.guide textarea { display: block; font: inherit; resize: vertical; background: var(--surface-muted) }
.guide button[data-copy="prompt"] { width: 100%; margin: 12px 0 8px }
.guide input[readonly] { display: block }
.invite-option { display: flex; align-items: flex-start; gap: 10px; cursor: pointer }
@media (max-width: 560px) {
    header { margin-bottom: 22px }
    section, fieldset, article { padding: 16px }
    fieldset { grid-template-columns: 1fr }
    .guide textarea { min-height: 14em }
}
"""


def hidden(name, value):
    return f'<input type="hidden" name="{name}" value="{html.escape(value, quote=True)}">'


def page(title: str, body: str, status: int = 200, *, script="", lang="en", header="", style=""):
    # Ordinary form POSTs need same-origin referrers to avoid Origin:null.
    headers = {**SECURE_HEADERS, "Referrer-Policy": "same-origin"}
    if script:
        nonce = secrets.token_urlsafe(24)
        headers["Content-Security-Policy"] += f"; script-src 'nonce-{nonce}'"
        body += f'<script nonce="{nonce}">{script}</script>'
    heading = html.escape(title)
    if not header:
        header = f"<header><span>✳ Google Health MCP</span></header><h1>{heading}</h1>"
    return HTMLResponse(
        f'<!doctype html><html lang="{lang}"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>{heading}</title><style>{STYLE}{style}</style></head>"
        f"<body><main>{header}{body}</main></body></html>",
        status_code=status,
        headers=headers,
    )
