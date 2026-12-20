"""Same-origin browser client. No MCP tokens or Google credentials in JavaScript."""

from datetime import date

from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from health_hub.auth import sessions
from health_hub.core.errors import HealthError
from health_hub.core.google import Counters
from health_hub.core.service import Caller
from health_hub.runtime import Runtime

from .connection_pages import language
from .pages import SECURE_HEADERS
from .summary import dashboard_summary

APP_HEADERS = {
    **SECURE_HEADERS,
    "Referrer-Policy": "same-origin",
    "Content-Security-Policy": (
        "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data:; connect-src 'self'; font-src 'self'; "
        "frame-ancestors 'none'; base-uri 'none'; form-action 'self' https://accounts.google.com"
    ),
}


def error(code, status):
    return JSONResponse({"error": code}, status, headers=SECURE_HEADERS)


def client_routes(runtime: Runtime):
    directory = runtime.settings.web_dir
    provider = runtime.oauth
    repository = provider.repository
    index_path = directory / "index.html"
    if not index_path.is_file():
        raise ValueError("HEALTH_WEB_DIR must point to a built frontend")

    async def index(request: Request):
        return FileResponse(index_path, headers=APP_HEADERS)

    async def login(request: Request):
        if request.headers.get("origin") != provider.origin:
            return error("ORIGIN_REQUIRED", 403)
        return provider.start_browser_login(language(request, request.query_params.get("lang")))

    async def logout(request: Request):
        if request.headers.get("origin") != provider.origin:
            return error("ORIGIN_REQUIRED", 403)
        return sessions.sign_out(repository, request.cookies.get(sessions.COOKIE, ""))

    def signed_out():
        return JSONResponse(
            {"error": "SIGN_IN_REQUIRED", "invitations": bool(provider.admin.owner)},
            401,
            headers=SECURE_HEADERS,
        )

    async def summary(request: Request):
        if request.headers.get("x-health-hub") != "web":
            return error("WEB_REQUEST_REQUIRED", 403)
        session = request.cookies.get(sessions.COOKIE, "")
        uid = sessions.owner(repository, session)
        if not uid:
            return signed_out()
        try:
            last = date.fromisoformat(request.query_params["date"])
            days = int(request.query_params["days"])
            if days not in (7, 14, 30) or not 1900 <= last.year <= 2100:
                raise ValueError
        except (KeyError, ValueError):
            return error("INVALID_PERIOD", 400)
        try:
            caller = Caller(uid, repository.credentials(uid), Counters())
            data = await dashboard_summary(runtime.service, caller, last, days)
        except HealthError:
            return error("GOOGLE_UNAVAILABLE", 502)
        if sessions.owner(repository, session) != uid:
            return signed_out()
        return JSONResponse(data, headers=SECURE_HEADERS)

    return [
        Route("/app/", index),
        Mount("/app/assets", app=StaticFiles(directory=directory / "assets")),
        Route("/app/login", login, methods=["POST"]),
        Route("/app/logout", logout, methods=["POST"]),
        Route("/api/v1/summary", summary),
    ]
