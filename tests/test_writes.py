import json
from contextlib import asynccontextmanager
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from oauth_flow import ORIGIN, authorization_code, begin, exchange, register

from health_mcp.catalog import GOOGLE_WRITES, SCOPES, WRITE_SCOPES

AT = "2026-03-16T08:15:00+03:00"
SPAN = {"start": AT, "end": "2026-03-16T09:00:00+03:00"}
WRITE = "health:read health:write"
WATER = {"milliliters": 250, "at": AT}
EXAMPLES = {
    "log_water": ("hydration-log", WATER),
    "log_weight": ("weight", {"at": AT, "kg": 72.5}),
    "log_body_fat": ("body-fat", {"at": AT, "percent": 18.2}),
    "log_meal": (
        "nutrition-log",
        {
            "at": AT,
            "food": "Lunch",
            "meal_type": "LUNCH",
            "kcal": 520,
            "protein_g": 20,
            "carbs_g": 65,
            "fat_g": 20,
        },
    ),
    "log_workout": ("exercise", {**SPAN, "exercise_type": "RUNNING", "distance_m": 5500}),
    "log_sleep": ("sleep", {"start": "2026-03-15T23:00:00+03:00", "end": AT}),
}


async def connect(oauth, scopes=GOOGLE_WRITES, mcp_scope=WRITE, refresh="write-secret"):
    client, _, state = oauth
    state.update(scopes=SCOPES + list(scopes), refresh=refresh)
    registration = await register(client, scope=mcp_scope)
    _, code = await authorization_code(client, registration=registration)
    response = await exchange(client, registration, code)
    assert response.status_code == 200
    return registration, response.json()


@asynccontextmanager
async def session(client, tokens):
    client.headers["Authorization"] = "Bearer " + tokens["access_token"]
    async with streamable_http_client(ORIGIN + "/mcp", http_client=client) as (read, send, _):
        async with ClientSession(read, send) as mcp:
            await mcp.initialize()
            yield mcp


async def call(mcp, name, args=None):
    result = await mcp.call_tool(name, args or {})
    assert not result.isError, result
    return result.structuredContent or json.loads(result.content[0].text)


@pytest.mark.parametrize(
    "scope,expected", [("health:read", SCOPES), (WRITE, SCOPES + GOOGLE_WRITES)]
)
async def test_google_prompt_matches_mcp_request(oauth, scope, expected):
    client, _, _ = oauth
    reg = await register(client, scope=scope)
    _, rid, csrf = await begin(client, reg)
    redirect = await client.post(
        "/oauth/consent", headers={"Origin": ORIGIN}, data={"request": rid, "csrf": csrf}
    )
    assert parse_qs(urlsplit(redirect.headers["location"]).query)["scope"] == [" ".join(expected)]


async def test_six_manual_records_and_cache(oauth):
    client, runtime, state = oauth
    _, tokens = await connect(oauth)
    async with session(client, tokens) as mcp:
        tools = {t.name: t for t in (await mcp.list_tools()).tools}
        assert set((await call(mcp, "get_data_status"))["writable_data_types"]) == set(WRITE_SCOPES)
        assert not (await call(mcp, "get_profile"))["cache_hit"]
        assert (await call(mcp, "get_profile"))["cache_hit"]
        for tool, (name, args) in EXAMPLES.items():
            assert not tools[tool].annotations.readOnlyHint
            result = await call(mcp, tool, args)
            assert result == {"status": "created", "data_type": name, "record_id": "abc123"}
            request = state["writes"][-1]
            assert request.url.path == f"/v4/users/me/dataTypes/{name}/dataPoints"
            assert json.loads(request.content)["dataSource"] == {"recordingMethod": "MANUAL"}
            assert (await call(mcp, tool, args))["status"] == "already_created"
        assert not (await call(mcp, "get_profile"))["cache_hit"]
    assert len(state["writes"]) == 6
    water, weight, fat, meal, sport, sleep = [json.loads(r.content) for r in state["writes"]]
    assert water["hydrationLog"]["amountConsumed"]["milliliters"] == 250
    assert weight["weight"] == {
        "weightGrams": 72500,
        "sampleTime": {"physicalTime": "2026-03-16T05:15:00Z", "utcOffset": "10800s"},
    }
    assert fat["bodyFat"]["percentage"] == 18.2
    assert meal["nutritionLog"]["nutrients"] == [{"nutrient": "PROTEIN", "quantity": {"grams": 20}}]
    assert sport["exercise"]["metricsSummary"] == {"distanceMillimeters": 5500000}
    assert set(sleep["sleep"]) == {"interval"}
    with runtime.store.connect() as db:
        dump = "\n".join(db.iterdump())
    assert "write-secret" not in dump and "Lunch" not in dump


async def test_grants_are_client_bound_and_refresh_cannot_escalate(oauth):
    client, _, state = oauth
    reg, read = await connect(oauth, mcp_scope="health:read")
    _, limited = await connect(oauth, [WRITE_SCOPES["weight"]], refresh="limited")
    full_reg, full = await connect(oauth, refresh="full")
    assert (
        await client.post(
            "/token",
            data={
                "grant_type": "refresh_token",
                "scope": WRITE,
                "refresh_token": read["refresh_token"],
                "client_id": reg["client_id"],
            },
        )
    ).status_code == 400
    async with session(client, read) as mcp:
        assert (await mcp.call_tool("log_water", WATER)).isError
    async with session(client, limited) as mcp:
        assert (await mcp.call_tool("log_water", WATER)).isError
        assert set((await call(mcp, "get_data_status"))["writable_data_types"]) == {
            "weight",
            "body-fat",
        }
    assert not state["writes"]
    response = await client.post(
        "/token",
        data={
            "grant_type": "refresh_token",
            "refresh_token": full["refresh_token"],
            "client_id": full_reg["client_id"],
        },
    )
    assert response.status_code == 200
    async with session(client, response.json()) as mcp:
        assert (await call(mcp, "log_water", WATER))["status"] == "created"
    assert len(state["writes"]) == 1


@pytest.mark.parametrize("failure", ["timeout", "pending", "503", "wrong_record"])
async def test_ambiguous_write_never_retried(oauth, failure):
    client, _, state = oauth
    _, tokens = await connect(oauth)

    def create(req):
        if failure == "timeout":
            raise httpx.ReadTimeout("private")
        if failure == "wrong_record":
            return httpx.Response(
                200,
                json={"done": True, "response": {"name": "users/1/dataTypes/sleep/dataPoints/1"}},
            )
        return httpx.Response(503 if failure == "503" else 200, json={"done": False})

    state["create"] = create
    async with session(client, tokens) as mcp:
        for _ in range(2):
            result = await mcp.call_tool("log_water", WATER)
            assert result.isError and "WRITE_UNCONFIRMED" in str(result)
    assert len(state["writes"]) == 1


async def test_invalid_inputs_and_google_rejection(oauth):
    client, _, state = oauth
    _, tokens = await connect(oauth)
    async with session(client, tokens) as mcp:
        for tool, args in [
            ("log_water", {**WATER, "milliliters": -1}),
            ("log_sleep", {"start": AT, "end": AT}),
            ("log_weight", {"kg": 75, "at": "2026-03-18T08:01:00"}),
            ("log_body_fat", {"percent": 101, "at": AT}),
        ]:
            assert (await mcp.call_tool(tool, args)).isError
        assert not state["writes"]
        state["create"] = lambda req: httpx.Response(
            200, json={"done": True, "error": {"message": "secret"}}
        )
        result = await mcp.call_tool("log_water", WATER)
        assert result.isError and "secret" not in str(result)
        del state["create"]
        assert (await call(mcp, "log_water", WATER))["status"] == "created"
