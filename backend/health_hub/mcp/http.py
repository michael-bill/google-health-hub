"""Bearer authentication is scoped to the MCP endpoint and its downloads."""

import re

from starlette.middleware import Middleware
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse
from starlette.routing import Route
from starlette.types import ASGIApp

from health_hub.core.catalog import MUTATIONS
from health_hub.core.google import Counters
from health_hub.runtime import Runtime


class MCPAuthentication:
    def __init__(self, app, runtime):
        self.app, self.runtime = app, runtime

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = {k.lower(): v for k, v in scope.get("headers", [])}
        oauth = self.runtime.oauth
        auth = headers.get(b"authorization", b"")
        uid = None
        if auth.startswith(b"Bearer ") and len(auth) < 1024:
            try:
                token = auth[7:].decode("ascii")
                if oauth:
                    access = await oauth.load_access_token(token)
                    uid = access.subject if access else None
                    if access and MUTATIONS.intersection(access.scopes):
                        scope["write_family"] = access.claims["family"]
                        scope["permissions"] = frozenset(access.scopes)
                else:
                    uid = self.runtime.store.authenticate(token)
            except UnicodeError:
                pass
        if uid is None:
            self.runtime.store.event(
                None,
                "transport_auth",
                "denied",
                0,
                Counters(),
                "MCP_AUTHENTICATION_REQUIRED",
            )
            return await JSONResponse(
                {"error": "MCP_AUTHENTICATION_REQUIRED"},
                401,
                headers={
                    "WWW-Authenticate": (
                        f'Bearer resource_metadata="{oauth.origin}/.well-known/oauth-protected-resource/mcp"'
                        if oauth
                        else "Bearer"
                    )
                },
            )(scope, receive, send)
        if sum(len(k) + len(v) for k, v in scope.get("headers", [])) > 32768:
            return await JSONResponse({"error": "HEADERS_TOO_LARGE"}, 431)(scope, receive, send)
        scope["health_user"] = uid
        return await self.app(scope, receive, send)


def protected_routes(runtime: Runtime, transport: ASGIApp) -> list[Route]:
    async def download(request: Request):
        uid = request.scope["health_user"]
        eid = request.path_params["export_id"]
        if re.fullmatch(r"[a-f0-9]{32}", eid) and runtime.store.export_ready(uid, eid):
            for suffix in (".jsonl", ".tcx"):
                path = runtime.settings.export_dir / (eid + suffix)
                if path.is_file():
                    runtime.store.event(uid, "download_export", "ok", 0, Counters())
                    return FileResponse(
                        path,
                        filename=eid + suffix,
                        headers={"Cache-Control": "no-store"},
                    )
        return JSONResponse({"error": "EXPORT_NOT_FOUND_OR_INCOMPLETE"}, 404)

    auth = [Middleware(MCPAuthentication, runtime=runtime)]
    return [
        Route("/mcp", transport, middleware=auth),
        Route("/exports/{export_id}", download, methods=["GET"], middleware=auth),
    ]
