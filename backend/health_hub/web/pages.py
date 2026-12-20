"""Private browser pages shared by OAuth and the invitation manager."""

import html
import secrets
from importlib.resources import files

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

STYLE = files(__package__).joinpath("styles.css").read_text(encoding="utf-8")


def hidden(name, value):
    return f'<input type="hidden" name="{name}" value="{html.escape(value, quote=True)}">'


def page(title: str, body: str, status: int, *, script, lang, header, style, layout, footer):
    # Ordinary form POSTs need same-origin referrers to avoid Origin:null.
    headers = {**SECURE_HEADERS, "Referrer-Policy": "same-origin"}
    if script:
        nonce = secrets.token_urlsafe(24)
        headers["Content-Security-Policy"] += f"; script-src 'nonce-{nonce}'"
        script = f'<script nonce="{nonce}">{script}</script>'
    heading = html.escape(title)
    return HTMLResponse(
        f'<!doctype html><html lang="{lang}"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>{heading}</title><style>{STYLE}{style}</style></head>"
        f'<body class="{layout}">{header}<main>{body}</main>{footer}{script}</body></html>',
        status_code=status,
        headers=headers,
    )
