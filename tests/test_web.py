from dataclasses import replace
from datetime import date
from unittest.mock import AsyncMock
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from oauth_flow import ORIGIN, authorization_code, exchange

from health_hub.app import make_app
from health_hub.auth import sessions
from health_hub.core.catalog import CATALOG, DASHBOARD_SCOPES, GOOGLE_SCOPE
from health_hub.core.service import SUMMARY_MODES
from health_hub.core.store import digest
from health_hub.runtime import Runtime
from health_hub.web.admin import ADMIN_COOKIE
from health_hub.web.summary import dashboard_summary

ORIGIN_HEADER = {"Origin": ORIGIN}
WEB = {"X-Health-Hub": "web"}
URL = "/api/v1/summary?date=2026-05-10&days=7"


async def login(client):
    start = await client.post("/app/login", headers=ORIGIN_HEADER)
    params = parse_qs(urlsplit(start.headers["location"]).query)
    assert params["access_type"] == ["online"]
    assert params["scope"] == ["https://www.googleapis.com/auth/googlehealth.profile.readonly"]
    return await client.get(
        "/oauth/google/callback", params={"state": params["state"][0], "code": "fake"}
    )


async def test_web_login_requires_existing_account_and_own_cookie(oauth):
    client, runtime, state = oauth
    assert (await client.post("/app/login")).status_code == 403
    response = await login(client)
    assert response.status_code == 400
    assert sessions.COOKIE not in client.cookies
    registration, code = await authorization_code(client)
    tokens = (await exchange(client, registration, code)).json()
    bearer = {"Authorization": "Bearer " + tokens["access_token"]}
    assert (await client.get(URL, headers={**WEB, **bearer})).status_code == 401
    state["account"] = "stranger"
    assert (await login(client)).status_code == 400
    state["account"] = "alice-google"
    response = await login(client)
    assert response.status_code == 303 and response.headers["location"] == "/app/"
    cookie = response.headers["set-cookie"]
    assert "Secure" in cookie and "HttpOnly" in cookie and "SameSite=lax" in cookie
    assert ADMIN_COOKIE not in client.cookies
    assert (await client.post("/mcp", json={})).status_code == 401
    assert (await client.get(URL)).status_code == 403
    assert (await client.get(URL.replace("days=7", "days=365"), headers=WEB)).status_code == 400
    result = await client.get(URL, headers=WEB)
    assert result.status_code == 200 and result.headers["cache-control"] == "no-store"
    assert len(result.json()["days"]) == 7
    assert state["account"] not in result.text and state["refresh"] not in result.text
    token = client.cookies[sessions.COOKIE]
    with runtime.store.connect() as db:
        row = db.execute("SELECT * FROM web_sessions").fetchone()
        assert row["hash"] == digest(token)
    assert (
        await client.post("/app/logout", headers={"Origin": "https://other.invalid"})
    ).status_code == 403
    assert (await client.post("/app/logout", headers=ORIGIN_HEADER)).status_code == 303
    assert sessions.owner(runtime.oauth.repository, token) is None
    assert (await client.get(URL, headers=WEB)).status_code == 401
    assert await runtime.oauth.load_access_token(tokens["access_token"])


async def test_web_static_assets_and_no_directory_escape(oauth):
    client, _, _ = oauth
    html = await client.get("/app/")
    assert 'href="/app/"' in (await client.get("/")).text
    assert html.status_code == 200 and "Hub" in html.text
    assert html.headers["referrer-policy"] == "same-origin"
    assert "frame-ancestors 'none'" in html.headers["content-security-policy"]
    assert (await client.get("/app/assets/test.js")).status_code == 200
    assert (await client.get("/app/assets/%2e%2e/index.html")).status_code == 404
    assert (await client.get("/app/key.json")).status_code == 404


@pytest.mark.parametrize("reason", ["disabled", "disconnected", "expired", "changed"])
async def test_browser_session_rechecks_connection(oauth, reason):
    client, runtime, state = oauth
    await authorization_code(client)
    await login(client)
    response = await client.get(URL, headers=WEB)
    assert response.status_code == 200
    if reason == "disabled":
        runtime.store.disable_user("alice")
    if reason == "disconnected":
        runtime.oauth.repository.revoke_user(runtime.settings.admin_user_id)
    if reason == "expired":
        with runtime.store.connect() as db:
            db.execute("UPDATE web_sessions SET expires_at=0")
        runtime.oauth.repository.prune()
    if reason == "changed":
        state["account"] = "other"
    response = await client.get(URL, headers=WEB)
    assert response.status_code == (502 if reason == "changed" else 401)
    assert "days" not in response.json()


async def test_browser_summary_pagination_units_and_civil_dates(service, caller):
    stamp = {"year": 2026, "month": 5, "day": 10}
    start = {"date": stamp}

    def page(*data):
        return {"complete": True, "data": list(data)}

    service.check_identity = AsyncMock()
    service.summary = AsyncMock(
        return_value={
            "metrics": {
                "steps": {"complete": False, "data": [], "next_cursor": "page2"},
                "distance": page(
                    {"civilStartTime": start, "distance": {"millimetersSum": "1420000"}}
                ),
                "weight": page(
                    *[
                        {
                            "weight": {
                                "sampleTime": {
                                    "civilTime": start,
                                    "physicalTime": f"2026-05-10T{hour}:00:00Z",
                                },
                                "weightGrams": grams,
                            }
                        }
                        for hour, grams in ((18, 70000), (10, 72000))
                    ]
                ),
                "daily-resting-heart-rate": page(
                    {"dailyRestingHeartRate": {"date": stamp, "beatsPerMinute": "60"}}
                ),
                "sleep": page(
                    {
                        "sleep": {
                            "interval": {
                                "endTime": "2026-05-09T23:25:00Z",
                                "endUtcOffset": "10800s",
                            },
                            "summary": {
                                "minutesAsleep": "397",
                                "stagesSummary": [{"type": "LIGHT", "minutes": "205"}],
                            },
                        }
                    }
                ),
                "exercise": page(
                    {
                        "exercise": {
                            "exerciseType": "WALKING",
                            "interval": {
                                "startTime": "2026-05-10T08:00:00Z",
                                "startUtcOffset": "10800s",
                            },
                            "activeDuration": "900s",
                            "metricsSummary": {"steps": "50"},
                            "notes": "private",
                        }
                    }
                ),
                "nutrition-log": page(
                    {
                        "civilStartTime": start,
                        "nutritionLog": {
                            "energy": {"kcalSum": 100},
                            "nutrients": [{"nutrient": "PROTEIN", "quantity": {"gramsSum": 4}}],
                        },
                    }
                ),
                "hydration-log": page(
                    {
                        "civilStartTime": start,
                        "hydrationLog": {"amountConsumed": {"millilitersSum": 350}},
                    }
                ),
                "daily-oxygen-saturation": {"error": {"code": "FAILED"}},
            }
        }
    )
    service.next_page = AsyncMock(
        return_value=page({"civilStartTime": start, "steps": {"countSum": "0"}})
    )
    result = await dashboard_summary(service, caller, date(2026, 5, 10), 7)
    service.check_identity.assert_awaited_once_with(caller)
    service.summary.assert_awaited_once_with(caller, "2026-05-04", "2026-05-11")
    assert result["days"][0] == {"date": "2026-05-04"}
    row = result["days"][-1]
    assert (row["steps"], row["distance"], row["weight"], row["pulse"]) == (0, 1.42, 70, 60)
    assert row["sleep"] == 397 and row["stages"] == {"LIGHT": 205}
    assert row["food"] == 100 and row["protein"] == 4 and row["water"] == 350
    assert row["training"] == 15 and result["workouts"][0]["time"] == "11:00"
    assert "private" not in str(result) and result["partial"] == ["daily-oxygen-saturation"]


async def test_public_guide_never_echoes_a_remembered_invitation(oauth):
    client, _, _ = oauth
    client.cookies.set("__Host-health-invite", "gh_" + "Z" * 43)
    home = await client.get("/")
    assert 'href="/connect"' in home.text and 'href="/join"' in home.text
    for url in ("/", "/connect"):
        page = await client.get(url)
        assert page.status_code == 200 and page.headers["cache-control"] == "no-store"
        assert ORIGIN + "/mcp" in page.text and "Z" * 43 not in page.text
        assert (
            'id="code"' not in page.text
            and "script-src 'nonce-" in page.headers["content-security-policy"]
        )
    assert 'href="/app/"' in home.text


async def test_mcp_only_installation_keeps_original_invitation_path(oauth):

    _, runtime, _ = oauth
    no_web = Runtime(
        replace(runtime.settings, web_dir=None), store=runtime.store, google=runtime.google
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=make_app(no_web)), base_url=ORIGIN
    ) as client:
        home = await client.get("/")
        assert 'href="/connect"' in home.text and 'href="/app/"' not in home.text
        join = await client.get("/join")
        assert 'value="mcp"' in join.text and 'value="web"' not in join.text
        assert (await client.get("/app/")).status_code == 404


def test_dashboard_permissions_cover_exactly_the_displayed_categories():

    categories = {scope for key in SUMMARY_MODES for scope in CATALOG[key]["scopes"]}
    assert set(DASHBOARD_SCOPES) == {
        GOOGLE_SCOPE + scope for scope in categories | {"profile.readonly"}
    }
