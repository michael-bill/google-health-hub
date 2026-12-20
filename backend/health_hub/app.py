"""HTTP entry point for Google Health Hub."""

from contextlib import asynccontextmanager
from urllib.parse import urlsplit

from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from .mcp.http import protected_routes
from .mcp.server import make_server
from .runtime import Runtime


async def healthz(request: Request) -> JSONResponse:
    return JSONResponse({"status": "ok"})


def make_app(runtime: Runtime) -> Starlette:
    transport = make_server(runtime).streamable_http_app()

    @asynccontextmanager
    async def lifespan(app):
        try:
            async with transport.router.lifespan_context(transport):
                yield
        finally:
            await runtime.google.close()

    routes = [Route("/healthz", healthz), *protected_routes(runtime, transport)]
    middleware = []
    if runtime.oauth:
        from .auth.oauth import OAuthBoundary

        routes.extend(runtime.oauth.routes())
        if runtime.settings.web_dir:
            from .web.client import client_routes

            routes.extend(client_routes(runtime))
        middleware = [
            Middleware(
                TrustedHostMiddleware,
                allowed_hosts=[
                    urlsplit(runtime.settings.public_url).hostname,
                    "127.0.0.1",
                    "localhost",
                ],
            ),
            Middleware(OAuthBoundary, provider=runtime.oauth),
        ]
    return Starlette(routes=routes, middleware=middleware, lifespan=lifespan)
