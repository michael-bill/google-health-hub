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
*{box-sizing:border-box}
html[lang=ru] [lang=en],html[lang=en] [lang=ru]{display:none}
body{font:16px/1.5 system-ui,sans-serif;color:#173b33;background:#f3f7f5;margin:0}
main{width:min(100% - 32px,690px);margin:clamp(20px,7vh,80px) auto}
header,article,.line{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}
header{color:#196451;font-weight:650;font-size:15px;margin-bottom:22px}
header span:first-letter{color:#12885e}
section,article,fieldset{background:white;border:1px solid #d6e5dd;border-radius:16px;padding:20px;margin:14px 0}
fieldset{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:16px;align-items:end}
fieldset button{grid-column:1/-1}input,select{min-height:48px}h1,h2{line-height:1.15;letter-spacing:-.03em}
h1{font-size:clamp(27px,6vw,36px);margin:12px 0}
h2{font-size:21px;margin:32px 0 12px}
.guide h2,.guide details:first-child{margin-top:0}
.guide summary{font-weight:600;color:#126048}
.invite-option{display:flex;align-items:flex-start;gap:10px;cursor:pointer}
.guide textarea{display:block;font:inherit;line-height:1.45;resize:vertical;background:#f3f7f5}
.guide button[data-copy="prompt"]{width:100%;margin:12px 0 8px}
.guide input[readonly]{display:block}
p{margin:12px 0}small,.muted{color:#526b65}small{display:block;font-size:14px}
label{font-weight:550;display:block}input,button,select,textarea{font:inherit;padding:11px 14px;border:1px solid #b8cdc5;border-radius:10px}
summary{cursor:pointer}details{margin-top:16px}input[readonly]{margin-bottom:8px}input,textarea,select{min-width:0;width:100%;margin-top:5px;background:white;color:#173b33}
textarea,input[readonly],code{overflow-wrap:anywhere;font:14px/1.5 ui-monospace,monospace}
button{color:white;background:#126048;font-weight:600;cursor:pointer;border-color:transparent}
button:hover{background:#0b4535}button:disabled{opacity:.5;cursor:default}
button.secondary{color:#1f5548;background:transparent;border-color:#acc6bb;font-size:14px;padding:7px 12px}
button.danger{color:#a63628}strong{overflow-wrap:anywhere}article div{flex:1;min-width:135px}
.ok{background:#e2f5e9;border-color:#add8bd}a{color:#09523d}
@media(max-width:560px){fieldset{grid-template-columns:1fr}section,fieldset,article{padding:15px}
.guide textarea{min-height:14em}}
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
