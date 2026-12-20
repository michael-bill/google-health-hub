import re
from urllib.parse import parse_qs, urlsplit

import pytest
from oauth_flow import ORIGIN, authorization_code, begin, exchange, register
from starlette.requests import Request

from health_hub.core.catalog import GOOGLE_WRITES, SCOPES
from health_hub.web.connection_pages import LANG_COOKIE, language


@pytest.mark.parametrize(
    "header,expected",
    [
        ("ru-RU, en;q=0.8", "ru"),
        ("en-US, ru;q=0.8", "en"),
        ("en;q=0.6, ru;q=0.9", "ru"),
        ("de,ru;q=0,fr", "en"),
        ("ru;q=bad,en", "en"),
        ("fr, *", "en"),
    ],
)
def test_language_priority(header, expected):
    request = Request({"type": "http", "headers": [(b"accept-language", header.encode())]})
    assert language(request) == expected
    assert language(request, "de") == expected
    assert language(request, "ru") == "ru"


async def test_user_language_and_safe_consent_fields(oauth):
    client, _, _ = oauth
    client.headers["accept-language"] = "ru"
    reg = await register(client, client_name="<script>test</script>")
    _, rid, _ = await begin(client, reg)
    form = await client.get("/oauth/consent", params={"request": rid})
    assert '<html lang="ru">' in form.text
    assert "&lt;script&gt;test&lt;/script&gt;" in form.text
    assert "<script>test</script>" not in form.text
    assert 'data-lang="ru"' in form.text and 'data-lang="en"' in form.text
    assert "health:write" not in form.text
    fields = re.findall('<input type="checkbox"[^>]+>', form.text)
    assert len(fields) == 3 and "checked disabled" in fields[0]
    assert all("checked" not in f for f in fields[1:])
    client.cookies.set(LANG_COOKIE, "en")
    form = await client.get("/oauth/consent", params={"request": rid})
    assert '<html lang="en">' in form.text
    csrf = re.search('name="csrf" value="([^"]+)"', form.text)[1]
    result = await client.post(
        "/oauth/consent",
        headers={"Origin": ORIGIN},
        data={"csrf": csrf, "request": rid, "lang": "ru", "scope": "health:delete"},
    )
    params = parse_qs(urlsplit(result.headers["location"]).query)
    assert params["hl"] == ["ru"] and params["scope"] == [" ".join(SCOPES)]


@pytest.mark.parametrize("requested", ["health:read", None])
@pytest.mark.parametrize(
    "choices,granted",
    [
        ((), "health:read"),
        (("create",), "health:read health:write"),
        (("delete",), "health:read health:delete"),
        (("create", "delete"), "health:read health:write health:delete"),
    ],
)
async def test_checkbox_grants_for_read_only_and_automatic_clients(
    oauth, requested, choices, granted
):
    client, _, state = oauth
    state.update(scopes=SCOPES + GOOGLE_WRITES)
    reg = await register(client, **({"scope": requested} if requested else {}))
    if not requested:
        reg.pop("scope")
    _, code = await authorization_code(client, registration=reg, choices=choices)
    tokens = (await exchange(client, reg, code)).json()
    assert tokens["scope"] == granted
    refresh = {
        "grant_type": "refresh_token",
        "client_id": reg["client_id"],
        "refresh_token": tokens["refresh_token"],
    }
    if "delete" not in choices:
        illegal = await client.post(
            "/token", data={**refresh, "scope": "health:read health:delete"}
        )
        assert illegal.status_code == 400
    result = await client.post("/token", data=refresh)
    assert result.status_code == 200 and result.json()["scope"] == granted


async def test_google_denial_overrides_both_checkboxes(oauth):
    client, runtime, _ = oauth
    reg, code = await authorization_code(client, choices=("create", "delete"))
    tokens = (await exchange(client, reg, code)).json()
    assert tokens["scope"] == "health:read"
    with runtime.store.connect() as db:
        assert db.execute("SELECT COUNT(*) FROM google_write_grants").fetchone()[0] == 0


async def test_refresh_cannot_restore_deselected_delete_permission(oauth):
    client, runtime, state = oauth
    state["scopes"] = SCOPES + GOOGLE_WRITES
    reg, code = await authorization_code(client, choices=("create", "delete"))
    tokens = (await exchange(client, reg, code)).json()
    request = {
        "grant_type": "refresh_token",
        "client_id": reg["client_id"],
        "refresh_token": tokens["refresh_token"],
        "scope": "health:read health:write",
    }
    reduced = (await client.post("/token", data=request)).json()
    assert reduced["scope"] == request["scope"]
    assert await runtime.oauth.load_access_token(tokens["access_token"]) is None
    request.update(refresh_token=reduced["refresh_token"], scope="health:read health:delete")
    assert (await client.post("/token", data=request)).status_code == 400


async def test_language_on_invitation_and_error_pages(oauth):
    client, _, _ = oauth
    client.headers["accept-language"] = "ru-RU,en;q=0.8"
    assert '<html lang="ru">' in (await client.get("/join")).text
    client.cookies.set(LANG_COOKIE, "en")
    failed = await client.get("/oauth/consent")
    assert failed.status_code == 400 and '<html lang="en">' in failed.text
    assert 'data-lang="ru"' in failed.text
    assert 'data-lang="en"' in failed.text
