"""Resolve an MCP caller, check access and record each tool invocation."""

import asyncio
import time

from mcp.server.fastmcp import Context

from health_hub.core.catalog import WRITE
from health_hub.core.errors import HealthError
from health_hub.core.google import Counters, Credentials
from health_hub.core.service import Caller
from health_hub.runtime import Runtime


class ToolCalls:
    def __init__(self, runtime: Runtime, local_caller: tuple[str, Credentials] | None = None):
        self.runtime = runtime
        self.local_caller = local_caller

    def caller(self, ctx: Context) -> Caller:
        request = ctx.request_context.request
        if request is None:
            if self.local_caller is None:
                raise HealthError("LOCAL_USER_NOT_CONFIGURED")
            uid, creds = self.local_caller
            return Caller(uid, creds, Counters())
        uid = request.scope.get("health_user")
        if uid is None:
            raise HealthError("MCP_AUTHENTICATION_REQUIRED")
        if self.runtime.oauth:
            family = request.scope.get("write_family")
            if family:
                creds, scopes = self.runtime.oauth.repository.writer(uid, family)
                return Caller(uid, creds, Counters(), scopes, family, request.scope["permissions"])
            return Caller(uid, self.runtime.oauth.repository.credentials(uid), Counters())
        headers = request.headers
        # A remote caller NEVER inherits the owner's refresh token.
        cid = headers.get("x-google-client-id")
        secret = headers.get("x-google-client-secret")
        if bool(cid) != bool(secret):
            raise HealthError("BOTH_GOOGLE_CLIENT_CREDENTIALS_REQUIRED")
        creds = Credentials(
            cid or self.runtime.settings.client_id,
            secret or self.runtime.settings.client_secret,
            headers.get("x-google-refresh-token", ""),
        )
        return Caller(uid, creds, Counters())

    async def invoke(
        self, tool, ctx, handler, google_required=True, *, write_type=None, operation=WRITE
    ):
        started = time.monotonic()
        caller = None
        error = None
        outcome = "ok"
        try:
            caller = self.caller(ctx)
            if write_type:
                caller.require(operation, write_type)
            if google_required:
                await self.runtime.service.check_identity(caller)
            result = await handler(caller)
            if isinstance(result, dict) and result.get("error"):
                outcome = "partial"
                error = "PARTIAL_UPSTREAM_FAILURE"
            if (
                isinstance(result, dict)
                and result.get("metrics")
                and any("error" in v for v in result["metrics"].values())
            ):
                outcome = "partial"
                error = "PARTIAL_UPSTREAM_FAILURE"
            return result
        except HealthError as exc:
            outcome = "error"
            error = exc.code
            raise ValueError(exc.code) from None
        except asyncio.CancelledError:
            outcome = "cancelled"
            error = "REQUEST_CANCELLED"
            raise
        except Exception:
            outcome = "error"
            error = "INTERNAL_ERROR"
            raise ValueError("INTERNAL_ERROR") from None
        finally:
            self.runtime.store.event(
                caller.user_id if caller else None,
                tool,
                outcome,
                (time.monotonic() - started) * 1000,
                caller.counters if caller else Counters(),
                error,
            )
