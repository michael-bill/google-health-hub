import re
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlsplit

import pytest
from oauth_flow import ORIGIN, authorization_code, begin, exchange, google_redirect

from health_hub.core.errors import HealthError
from health_hub.core.google import Counters
from health_hub.web.admin import ADMIN_COOKIE
from health_hub.web.connection_pages import INVITE_COOKIE, LANG_COOKIE

HEADERS = {"Origin": ORIGIN}


async def callback(client, state):
    return await client.get("/oauth/google/callback", params={"state": state, "code": "fake"})


async def sign_in(client):
    start = await client.post("/admin", headers=HEADERS, data={"action": "login"})
    params = parse_qs(urlsplit(start.headers["location"]).query)
    assert params["access_type"] == ["online"]
    assert params["scope"] == ["https://www.googleapis.com/auth/googlehealth.profile.readonly"]
    return await callback(client, params["state"][0])


async def invite(oauth):
    client, runtime, _ = oauth
    await authorization_code(client)
    login = await sign_in(client)
    assert login.status_code == 303 and login.headers["location"] == "/admin"
    dashboard = await client.get("/admin")
    assert "Создать приглашение" in dashboard.text
    csrf = re.search('name="csrf" value="([^"]+)"', dashboard.text)[1]
    form = {"action": "create", "label": "<Alex>", "minutes": "15", "csrf": csrf}
    assert (await client.post("/admin", data=form)).status_code == 403
    assert (
        await client.post("/admin", headers=HEADERS, data={**form, "csrf": "wrong"})
    ).status_code == 403
    response = await client.post("/admin", headers=HEADERS, data=form)
    assert response.status_code == 200 and "&lt;Alex&gt;" in response.text
    token = re.search(r"/join#(gh_[\w-]+)", response.text)[1]
    assert token not in (await client.get("/admin")).text
    with runtime.store.connect() as db:
        row = db.execute("SELECT * FROM invitations").fetchone()
        assert row["expires_at"] - row["created_at"] == 900
        dump = "\n".join(db.iterdump())
    assert token not in dump
    assert client.cookies[ADMIN_COOKIE] not in dump
    return token, {"id": row["id"], "csrf": csrf}


async def test_guest_login_and_disabling(oauth):
    client, runtime, state = oauth
    token, fields = await invite(oauth)
    assert (await client.get("/join")).status_code == 200
    joined = await client.post("/join", headers=HEADERS, data={"invite": token})
    assert joined.status_code == 200
    prompt = re.search(r'<textarea id="prompt"[^>]*>(.*?)</textarea>', joined.text, re.S)[1]
    assert ORIGIN + "/mcp" in prompt
    assert token not in prompt and "/join" not in prompt
    assert client.cookies[INVITE_COOKIE] == token
    assert "HttpOnly" in joined.headers["set-cookie"]
    assert 0 < int(re.search(r"Max-Age=(\d+)", joined.headers["set-cookie"])[1]) <= 900
    state.update(account="friend", refresh="guest-refresh")
    reg, rid, csrf = await begin(client)
    response = await client.post(
        "/oauth/consent", headers=HEADERS, data={"csrf": csrf, "request": rid, "use_link": "yes"}
    )
    assert token not in response.headers["location"]
    google_state = parse_qs(urlsplit(response.headers["location"]).query)["state"][0]
    response = await callback(client, google_state)
    code = parse_qs(urlsplit(response.headers["location"]).query)["code"][0]
    tokens = (await exchange(client, reg, code)).json()
    access = await runtime.oauth.load_access_token(tokens["access_token"])
    assert access.subject != runtime.settings.admin_user_id
    assert (await client.post("/join", headers=HEADERS, data={"invite": token})).status_code == 400
    assert (
        await client.post("/admin", headers=HEADERS, data={**fields, "action": "disable"})
    ).status_code == 303
    assert not await runtime.oauth.load_access_token(tokens["access_token"])
    with pytest.raises(HealthError):
        runtime.oauth.repository.credentials(access.subject)
    assert runtime.oauth.repository.credentials(runtime.settings.admin_user_id)
    assert (
        await client.post("/admin", headers=HEADERS, data={**fields, "action": "logout"})
    ).status_code == 303
    assert ADMIN_COOKIE not in client.cookies


@pytest.mark.parametrize("revoke", ["before_form", "before_submit", "during_google", "never"])
async def test_remembered_invitation_cannot_block_reconnect(oauth, revoke):
    client, runtime, _ = oauth
    token, fields = await invite(oauth)
    await client.post("/join", headers=HEADERS, data={"invite": token})

    async def revoke_link():
        response = await client.post("/admin", headers=HEADERS, data={**fields, "action": "revoke"})
        assert response.status_code == 303

    if revoke == "before_form":
        await revoke_link()
    registration, rid, _ = await begin(client)
    form = await client.get("/oauth/consent", params={"request": rid})
    assert ('name="use_link"' in form.text) == (revoke != "before_form")
    assert (INVITE_COOKIE in client.cookies) == (revoke != "before_form")
    assert token not in form.text
    if revoke == "before_submit":
        await revoke_link()
    csrf = re.search('name="csrf" value="([^"]+)"', form.text)[1]
    redirect = await client.post(
        "/oauth/consent", headers=HEADERS, data={"csrf": csrf, "request": rid, "use_link": "yes"}
    )
    assert redirect.status_code == 303
    if revoke == "during_google":
        await revoke_link()
    response = await callback(
        client, parse_qs(urlsplit(redirect.headers["location"]).query)["state"][0]
    )
    assert INVITE_COOKIE not in client.cookies
    code = parse_qs(urlsplit(response.headers["location"]).query)["code"][0]
    tokens = (await exchange(client, registration, code)).json()
    access = await runtime.oauth.load_access_token(tokens["access_token"])
    assert access.subject == runtime.settings.admin_user_id
    with runtime.store.connect() as db:
        assert db.execute("SELECT member FROM invitations").fetchone()[0] is None


async def test_stale_browser_invitation_cannot_register_new_account(oauth):
    client, runtime, state = oauth
    token, _ = await invite(oauth)
    await client.post("/join", headers=HEADERS, data={"invite": token})
    _, rid, csrf = await begin(client)
    with runtime.store.connect() as db:
        db.execute("UPDATE invitations SET expires_at=0")
    state["account"] = "stranger"
    redirect = await client.post(
        "/oauth/consent", headers=HEADERS, data={"csrf": csrf, "request": rid, "use_link": "yes"}
    )
    result = await callback(
        client, parse_qs(urlsplit(redirect.headers["location"]).query)["state"][0]
    )
    assert result.status_code == 400 and "INVITATION_REQUIRED" in result.text


@pytest.mark.parametrize("reason", ["expire", "revoke", "already_used"])
async def test_invite_rechecked_at_callback(oauth, reason):
    client, runtime, state = oauth
    token, fields = await invite(oauth)
    _, pending = await google_redirect(client, invite=token)
    state.update(account="another-google")
    if reason == "expire":
        with runtime.store.connect() as db:
            db.execute("UPDATE invitations SET expires_at=0")
    elif reason == "revoke":
        revoked = await client.post("/admin", headers=HEADERS, data={**fields, "action": "revoke"})
        assert revoked.status_code == 303
    else:
        runtime.oauth.repository.save_connection(
            "faster-account", "fake-refresh", [], runtime.oauth.repository.invitation(token)
        )
    response = await callback(client, pending)
    assert response.status_code == 400 and "INVITATION_EXPIRED_OR_USED" in response.text


async def test_admin_requires_owner_google_identity_even_with_mcp_token(oauth):
    client, runtime, state = oauth
    reg, code = await authorization_code(client)
    access = (await exchange(client, reg, code)).json()["access_token"]
    client.headers["Authorization"] = "Bearer " + access
    assert "Создать приглашение" not in (await client.get("/admin")).text
    state["account"] = "stranger"
    denied = await sign_in(client)
    assert denied.status_code == 400 and "OWNER_LOGIN_REQUIRED" in denied.text
    assert ADMIN_COOKIE not in client.cookies
    with runtime.store.connect() as db:
        assert db.execute("SELECT COUNT(*) FROM admin_sessions").fetchone()[0] == 0


async def test_statistics_require_owner_and_only_show_tool_aggregates(oauth):
    client, runtime, _ = oauth
    url = "/admin?view=stats&days=7"
    store = runtime.store
    store.event("private-id", "get_sleep", "ok", 200, Counters(google_requests=3, cache_hits=2))
    store.event("private-id", "query_data", "error", 400, Counters(), "GOOGLE_PERMISSION_DENIED")
    store.event(None, "transport_auth", "denied", 0, Counters(), "MCP_AUTHENTICATION_REQUIRED")
    store.event("other-id", "download_export", "ok", 0, Counters())
    store.event("other-id", "log_water", "ok", 100, Counters())
    with store.connect() as db:
        old = (datetime.now(UTC) - timedelta(days=12)).isoformat()
        db.execute("UPDATE usage_events SET at=? WHERE tool='log_water'", (old,))
    assert "get_sleep" not in (await client.get(url)).text
    await authorization_code(client)
    await sign_in(client)
    result = await client.get(url)
    assert result.status_code == 200 and result.headers["cache-control"] == "no-store"
    assert result.text.count('role="img"') == 7
    assert "get_sleep" in result.text and "GOOGLE_PERMISSION_DENIED" in result.text
    assert '300<span lang="ru"> мс</span><span lang="en"> ms</span>' in result.text
    assert '<span lang="en">Users</span></small><b>1</b>' in result.text
    assert '<span lang="en">Calls</span></small><b>2</b>' in result.text
    for private in ("private-id", "other-id", "transport_auth", "download_export", "log_water"):
        assert private not in result.text
    assert "log_water" in (await client.get("/admin?view=stats&days=30")).text
    assert (await client.get("/admin?view=stats&days=90")).text.count('role="img"') == 90
    assert (await client.get("/admin?view=stats&days=oops")).text.count('role="img"') == 30
    with store.connect() as db:
        db.execute("DELETE FROM admin_sessions")
    assert "get_sleep" not in (await client.get(url)).text


async def test_empty_statistics(oauth):
    client, _, _ = oauth
    await authorization_code(client)
    await sign_in(client)
    result = await client.get("/admin?view=stats")
    assert "ещё не вызывали" in result.text
    assert 'role="img"' not in result.text


async def test_language_is_shared_across_home_and_admin(oauth):
    client, _, _ = oauth
    client.headers["Accept-Language"] = "ru-RU,en;q=0.8"
    for path in ("/", "/admin"):
        page = await client.get(path)
        assert '<html lang="ru">' in page.text
        assert 'data-lang="ru" aria-pressed="true"' in page.text
        assert 'data-lang="en" aria-pressed="false"' in page.text
    client.cookies.set(LANG_COOKIE, "en")
    start = await client.post("/admin", headers=HEADERS, data={"action": "login"})
    assert parse_qs(urlsplit(start.headers["location"]).query)["hl"] == ["en"]
    await authorization_code(client)
    await sign_in(client)
    for path in ("/", "/admin", "/admin?view=stats"):
        page = await client.get(path)
        assert '<html lang="en">' in page.text
        assert 'data-lang="en" aria-pressed="true"' in page.text
    admin = await client.get("/admin")
    assert 'placeholder="For example, Alex"' in admin.text
    assert 'value="60" label="1 hour"' in admin.text
    denied = await client.post("/admin", headers=HEADERS, data={"action": "create"})
    assert denied.status_code == 403
    assert "<title>Action unavailable</title>" in denied.text
