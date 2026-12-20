import asyncio
import re
from dataclasses import replace
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from health_hub.app import make_app
from health_hub.auth.oauth import challenge
from health_hub.auth.vault import TokenVault
from health_hub.core.catalog import SCOPES
from health_hub.core.google import GoogleClient
from health_hub.runtime import Runtime

ORIGIN = "https://health.test"
REDIRECT = "http://127.0.0.1:49123/callback"
VERIFIER = "a" * 64


@pytest.fixture
async def oauth(settings, store, caller, tmp_path):
    web = tmp_path / "dist"
    (web / "assets").mkdir(parents=True)
    (web / "index.html").write_text("<html>Hub</html>")
    (web / "assets" / "test.js").write_text("void 0")
    key = tmp_path / "key.json"
    key.write_text(TokenVault.create_key_ring())
    settings = replace(
        settings,
        auth_mode="oauth",
        web_dir=web,
        admin_user_id=caller.user_id,
        public_url=ORIGIN,
        token_key_file=key,
        allowed_hosts=("health.test",),
        allowed_origins=(ORIGIN,),
    )
    state = {"account": "alice-google", "scopes": SCOPES, "refresh": "private-google-refresh"}

    state["writes"] = []
    state["deletes"] = []

    def upstream(request):
        if request.url.host == "oauth2.googleapis.com":
            return httpx.Response(
                200,
                json={
                    "access_token": "private-google-access",
                    "expires_in": 3600,
                    "refresh_token": state["refresh"],
                    "scope": " ".join(state["scopes"]),
                },
            )
        if request.url.path.endswith("/identity"):
            return httpx.Response(200, json={"healthUserId": state["account"]})
        if request.method == "POST" and request.url.path.endswith("/dataPoints:batchDelete"):
            state["deletes"].append(request)
            if "delete" in state:
                return state["delete"](request)
            return httpx.Response(
                200,
                json={
                    "done": True,
                    "response": {
                        "@type": "type.googleapis.com/google.devicesandservices.health.v4.BatchDeleteDataPointsResponse"
                    },
                },
            )
        if request.method == "GET" and "/dataPoints/" in request.url.path:
            return httpx.Response(
                200,
                json={"name": request.url.path.removeprefix("/v4/"), **state.get("record", {})},
            )
        if request.method == "POST" and request.url.path.endswith("/dataPoints"):
            state["writes"].append(request)
            if "create" in state:
                return state["create"](request)
            return httpx.Response(
                200,
                json={
                    "done": True,
                    "response": {"name": request.url.path.removeprefix("/v4/") + "/abc123"},
                },
            )
        return httpx.Response(200, json={"dataPoints": [{"steps": {"count": "10"}}]})

    google = GoogleClient(httpx.AsyncClient(transport=httpx.MockTransport(upstream)))
    runtime = Runtime(settings, store=store, google=google)
    application = make_app(runtime)
    state["app"] = application
    ready, stop = asyncio.Event(), asyncio.Event()

    async def lifespan():
        async with application.router.lifespan_context(application):
            ready.set()
            await stop.wait()

    task = asyncio.create_task(lifespan())
    await ready.wait()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=application), base_url=ORIGIN
    ) as client:
        yield client, runtime, state
    stop.set()
    await task


async def register(client, **overrides):
    response = await client.post(
        "/register",
        json={
            "client_name": "Test client",
            "redirect_uris": [REDIRECT],
            "grant_types": ["authorization_code", "refresh_token"],
            "response_types": ["code"],
            "token_endpoint_auth_method": "none",
            **overrides,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


async def begin(client, registration=None):
    registration = registration or await register(client)
    response = await client.get(
        "/authorize",
        params={
            "client_id": registration["client_id"],
            "redirect_uri": REDIRECT,
            "response_type": "code",
            **({"scope": registration["scope"]} if registration.get("scope") else {}),
            "code_challenge": challenge(VERIFIER),
            "code_challenge_method": "S256",
            "state": "client-state",
            "resource": ORIGIN + "/mcp",
        },
    )
    assert response.status_code == 302
    request_id = parse_qs(urlsplit(response.headers["location"]).query)["request"][0]
    consent = await client.get(response.headers["location"])
    assert consent.status_code == 200
    assert consent.headers["referrer-policy"] == "same-origin"
    assert 'name="create"' in consent.text and 'name="delete"' in consent.text
    csrf = re.search(r'name="csrf" value="([^"]+)"', consent.text)[1]
    return registration, request_id, csrf


async def google_redirect(client, invite="alice-mcp", registration=None, *, choices=()):
    registration, request_id, csrf = await begin(client, registration)
    response = await client.post(
        "/oauth/consent",
        headers={"Origin": ORIGIN},
        data={
            "request": request_id,
            "csrf": csrf,
            "invite": invite,
            **{name: "yes" for name in choices},
        },
    )
    assert response.status_code == 303, response.text
    params = parse_qs(urlsplit(response.headers["location"]).query)
    assert params["code_challenge_method"] == ["S256"]
    assert params["redirect_uri"] == [ORIGIN + "/oauth/google/callback"]
    return registration, params["state"][0]


async def authorization_code(client, invite="alice-mcp", registration=None, *, choices=()):
    registration, state = await google_redirect(client, invite, registration, choices=choices)
    response = await client.get(
        "/oauth/google/callback", params={"state": state, "code": "fake-google-code"}
    )
    assert response.status_code == 303, response.text
    params = parse_qs(urlsplit(response.headers["location"]).query)
    assert params["state"] == ["client-state"]
    return registration, params["code"][0]


async def exchange(client, registration, code, **overrides):
    return await client.post(
        "/token",
        data={
            "grant_type": "authorization_code",
            "client_id": registration["client_id"],
            "code": code,
            "redirect_uri": REDIRECT,
            "code_verifier": VERIFIER,
            "resource": ORIGIN + "/mcp",
            **overrides,
        },
    )
