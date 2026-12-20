import asyncio
import json
from urllib.parse import parse_qs, urlsplit

import pytest
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from oauth_flow import ORIGIN, authorization_code, begin, exchange, google_redirect, register

from health_hub.auth.vault import TokenVault
from health_hub.core.catalog import SCOPES
from health_hub.core.errors import HealthError
from health_hub.core.store import digest


async def test_oauth_end_to_end_sdk_and_encrypted_storage(oauth):
    client, runtime, state = oauth
    discovery = await client.get("/.well-known/oauth-protected-resource/mcp")
    assert discovery.json()["resource"] == ORIGIN + "/mcp"
    assert discovery.json()["scopes_supported"] == ["health:read", "health:write", "health:delete"]
    challenge = (await client.post("/mcp")).headers["www-authenticate"]
    assert "resource_metadata=" in challenge and "scope=" not in challenge
    registration, code = await authorization_code(client)
    response = await exchange(client, registration, code)
    assert response.status_code == 200
    tokens = response.json()
    assert state["refresh"] not in response.text
    client.headers["Authorization"] = "Bearer " + tokens["access_token"]
    async with streamable_http_client(ORIGIN + "/mcp", http_client=client) as (read, write, _):
        async with ClientSession(read, write) as session:
            await session.initialize()
            result = await session.call_tool("query_data", {"data_type": "steps"})
            assert not result.isError
    with runtime.store.connect() as db:
        dump = "\n".join(db.iterdump())
        row = db.execute("SELECT * FROM google_connections").fetchone()
    for secret in (
        state["refresh"],
        "private-google-access",
        tokens["access_token"],
        tokens["refresh_token"],
        code,
    ):
        assert secret not in dump
    assert runtime.oauth.repository.credentials(row["owner"]).refresh_token == state["refresh"]


async def test_code_pkce_resource_client_binding_and_single_use(oauth):
    client, _, _ = oauth
    registration, code = await authorization_code(client)
    assert (await exchange(client, registration, code, code_verifier="wrong")).status_code == 400
    assert (
        await exchange(client, registration, code, resource="https://other.test/mcp")
    ).status_code == 400
    other = await register(client)
    assert (await exchange(client, other, code)).status_code == 400
    responses = await asyncio.gather(
        exchange(client, registration, code), exchange(client, registration, code)
    )
    assert sorted(r.status_code for r in responses) == [200, 400]


async def test_refresh_rotation_replay_revokes_family(oauth):
    client, runtime, _ = oauth
    registration, code = await authorization_code(client)
    old = (await exchange(client, registration, code)).json()
    request = {
        "grant_type": "refresh_token",
        "client_id": registration["client_id"],
        "refresh_token": old["refresh_token"],
    }
    response = await client.post("/token", data=request)
    assert response.status_code == 200
    new = response.json()
    assert new["refresh_token"] != old["refresh_token"]
    assert await runtime.oauth.load_access_token(old["access_token"]) is None
    assert await runtime.oauth.load_access_token(new["access_token"]) is not None
    assert (await client.post("/token", data=request)).status_code == 400
    assert await runtime.oauth.load_access_token(new["access_token"]) is None


async def test_consent_csrf_state_and_callback_browser_binding(oauth):
    client, _, _ = oauth
    registration, request_id, csrf = await begin(client)
    data = {"request": request_id, "csrf": csrf, "invite": "alice-mcp"}
    assert (await client.post("/oauth/consent", data=data)).status_code == 400
    assert (
        await client.post(
            "/oauth/consent", headers={"Origin": ORIGIN}, data={**data, "csrf": "wrong"}
        )
    ).status_code == 400
    response = await client.post("/oauth/consent", headers={"Origin": ORIGIN}, data=data)
    state = parse_qs(urlsplit(response.headers["location"]).query)["state"][0]
    cookie = client.cookies.get("__Host-health-login")
    client.cookies.clear()
    assert (
        await client.get("/oauth/google/callback", params={"state": state, "code": "fake"})
    ).status_code == 400
    client.cookies.set("__Host-health-login", cookie)
    assert (
        await client.get("/oauth/google/callback", params={"state": "wrong", "code": "fake"})
    ).status_code == 400
    assert (
        await client.get("/oauth/google/callback", params={"state": state, "code": "fake"})
    ).status_code == 303
    assert (
        await client.get("/oauth/google/callback", params={"state": state, "code": "fake"})
    ).status_code == 400


async def test_invitation_account_binding_and_existing_user_login(oauth):
    client, runtime, state = oauth
    _, google_state = await google_redirect(client, invite="")
    denied = await client.get(
        "/oauth/google/callback", params={"state": google_state, "code": "fake"}
    )
    assert denied.status_code == 400 and "INVITATION_REQUIRED" in denied.text
    await authorization_code(client)
    await authorization_code(client, invite="")
    state["account"] = "another-google-account"
    _, google_state = await google_redirect(client)
    denied = await client.get(
        "/oauth/google/callback", params={"state": google_state, "code": "fake"}
    )
    assert denied.status_code == 400 and "GOOGLE_ACCOUNT_MISMATCH" in denied.text
    with runtime.store.connect() as db:
        assert db.execute("SELECT COUNT(*) FROM google_connections").fetchone()[0] == 1


async def test_oauth_rejects_legacy_bearer_and_forwarded_google(oauth):
    client, _, _ = oauth
    response = await client.post(
        "/mcp",
        json={},
        headers={"Authorization": "Bearer alice-mcp", "X-Google-Refresh-Token": "owner-refresh"},
    )
    assert response.status_code == 401
    assert 'resource_metadata="' in response.headers["www-authenticate"]


async def test_revocation_disable_and_disconnect(oauth):
    client, runtime, _ = oauth
    registration, code = await authorization_code(client)
    tokens = (await exchange(client, registration, code)).json()
    assert (
        await client.post(
            "/revoke",
            data={"client_id": registration["client_id"], "token": tokens["refresh_token"]},
        )
    ).status_code == 200
    assert await runtime.oauth.load_access_token(tokens["access_token"]) is None
    registration, code = await authorization_code(client, invite="")
    tokens = (await exchange(client, registration, code)).json()
    access = await runtime.oauth.load_access_token(tokens["access_token"])
    runtime.oauth.repository.revoke_user(access.subject)
    assert await runtime.oauth.load_access_token(tokens["access_token"]) is None
    with pytest.raises(HealthError):
        runtime.oauth.repository.credentials(access.subject)


def test_vault_context_binding_and_key_rotation(tmp_path):
    key_file = tmp_path / "keys.json"
    ring = json.loads(TokenVault.create_key_ring())
    key_file.write_text(json.dumps(ring))
    vault = TokenVault(key_file)
    envelope = vault.seal("secret", "google:alice:client")
    with pytest.raises(HealthError):
        vault.open(envelope, "google:bob:client")
    ring["keys"]["v2"] = json.loads(TokenVault.create_key_ring())["keys"]["v1"]
    ring["active"] = "v2"
    key_file.write_text(json.dumps(ring))
    rotated = TokenVault(key_file)
    assert rotated.open(envelope, "google:alice:client") == "secret"
    assert json.loads(rotated.seal("secret", "google:alice:client"))["version"] == "v2"


async def test_scope_checks_expiry_and_unsafe_redirects(oauth):
    client, runtime, state = oauth
    state["scopes"] = [SCOPES[0]]
    _, google_state = await google_redirect(client)
    response = await client.get(
        "/oauth/google/callback", params={"state": google_state, "code": "fake"}
    )
    assert response.status_code == 400 and "GOOGLE_SCOPES_MISSING" in response.text
    response = await client.post(
        "/register",
        json={
            "redirect_uris": ["http://evil.test/callback"],
            "grant_types": ["authorization_code", "refresh_token"],
        },
    )
    assert response.status_code == 400
    state["scopes"] = SCOPES
    registration, code = await authorization_code(client)
    with runtime.store.connect() as db:
        db.execute("UPDATE oauth_codes SET expires_at=0 WHERE hash=?", (digest(code),))
    assert (await exchange(client, registration, code)).status_code == 400


async def test_two_users_cannot_read_each_others_exports(oauth):
    client, runtime, state = oauth
    registration, code = await authorization_code(client)
    alice = (await exchange(client, registration, code)).json()
    client.headers["Authorization"] = "Bearer " + alice["access_token"]
    async with streamable_http_client(ORIGIN + "/mcp", http_client=client) as (read, write, _):
        async with ClientSession(read, write) as session:
            await session.initialize()
            result = await session.call_tool("export_data", {"data_type": "steps"})
            assert not result.isError
            exported = result.structuredContent or json.loads(result.content[0].text)
    assert (await client.get(exported["download_path"])).status_code == 200

    runtime.store.add_user("bob", "bob-mcp")
    state["account"], state["refresh"] = "bob-google", "bob-google-refresh"
    registration, code = await authorization_code(client, invite="bob-mcp")
    bob = (await exchange(client, registration, code)).json()
    client.headers["Authorization"] = "Bearer " + bob["access_token"]
    # Supplying somebody else's Google token cannot override the authenticated owner.
    client.headers["X-Google-Refresh-Token"] = "private-google-refresh"
    assert (await client.get(exported["download_path"])).status_code == 404
    async with streamable_http_client(ORIGIN + "/mcp", http_client=client) as (read, write, _):
        async with ClientSession(read, write) as session:
            await session.initialize()
            result = await session.call_tool("read_export", {"export_id": exported["export_id"]})
            assert result.isError
    assert await runtime.oauth.load_access_token(alice["access_token"]) is not None
    runtime.store.disable_user("bob")
    assert (await client.post("/mcp", json={})).status_code == 401
    assert await runtime.oauth.load_access_token(alice["access_token"]) is not None


async def test_malformed_public_requests_and_expired_access(oauth):
    client, runtime, _ = oauth
    for path in ("/token", "/revoke"):
        response = await client.post(
            path, content=b"\xff", headers={"Content-Type": "application/x-www-form-urlencoded"}
        )
        assert response.status_code == 400
    registration, code = await authorization_code(client)
    tokens = (await exchange(client, registration, code)).json()
    with runtime.store.connect() as db:
        db.execute(
            "UPDATE oauth_grants SET expires_at=0 WHERE hash=?", (digest(tokens["access_token"]),)
        )
    response = await client.post(
        "/mcp", json={}, headers={"Authorization": "Bearer " + tokens["access_token"]}
    )
    assert response.status_code == 401
