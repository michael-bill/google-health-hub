"""MCP tool definitions shared by HTTP and stdio."""

from contextlib import asynccontextmanager

from mcp.server.fastmcp import Context, FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations

from health_hub.core.catalog import CATALOG, DELETE, GOOGLE_WRITES, SCOPES, WRITE, WRITE_SCOPES
from health_hub.runtime import Runtime

from .calls import ToolCalls


def make_server(runtime: Runtime, *, local_caller=None) -> FastMCP:
    s = runtime.settings
    invoke = ToolCalls(runtime, local_caller).invoke

    @asynccontextmanager
    async def lifespan(server):
        # FastMCP may enter this once per stateless HTTP request. Shared clients
        # must be closed by the ASGI application, not by an individual request.
        yield runtime

    mcp = FastMCP(
        "google-health",
        instructions=(
            "For general or daily overviews use get_health_summary. Cover all available categories, "
            "including logged nutrition (kcal and macros) and hydration. "
            "Check get_data_status for permissions and deletable_data_types. "
            "Only call log_* on explicit request. Confirm estimates first. "
            "Before deletion, show preview_delete results and wait for explicit user confirmation. "
            "Never retry unconfirmed writes or claim success. Check timestamps and units. "
            "Missing or partial data does not mean zero. Follow next_cursor until complete. "
            "For supported queries call list_data_types. "
            "Ranges are start-inclusive, end-exclusive. Date-only bounds use recorded civil time. "
            "Never request credentials as tool arguments. Results contain personal health data."
        ),
        host=s.host,
        port=s.port,
        stateless_http=True,
        json_response=True,
        log_level="CRITICAL",
        lifespan=lifespan,
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=list(s.allowed_hosts),
            allowed_origins=list(s.allowed_origins),
        ),
    )
    ro = ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=True)

    @mcp.tool(annotations=ro)
    async def list_data_types(ctx: Context) -> dict:
        """List all 37 supported types, read operations and required scopes. No health records are fetched."""

        async def run(c):
            return {
                "types": list(CATALOG.values()),
                "scopes": SCOPES,
                "route_export": "export_workout_route",
            }

        return await invoke("list_data_types", ctx, run, False)

    @mcp.tool(annotations=ro)
    async def get_profile(ctx: Context) -> dict:
        """Get the profile, including age when provided by Google."""
        return await invoke("get_profile", ctx, lambda c: runtime.service.account(c, "profile"))

    @mcp.tool(annotations=ro)
    async def get_settings(ctx: Context) -> dict:
        """Get account timezone, units and other available settings."""
        return await invoke("get_settings", ctx, lambda c: runtime.service.account(c, "settings"))

    @mcp.tool(annotations=ro)
    async def get_devices(ctx: Context) -> dict:
        """Get paired devices and their last sync times."""
        return await invoke(
            "get_devices", ctx, lambda c: runtime.service.account(c, "pairedDevices")
        )

    @mcp.tool(annotations=ro)
    async def get_data_status(ctx: Context) -> dict:
        """Check writable_data_types for logging and deletable_data_types for removing MCP entries."""

        async def run(c):
            access = await runtime.google.access(c.credentials, c.counters)

            def allowed_types(operation):
                return [
                    name
                    for name, scope in WRITE_SCOPES.items()
                    if c.allows(operation, name) and scope in access.scopes
                ]

            return {
                "connected": True,
                "granted_scopes": access.scopes,
                "writable_data_types": allowed_types(WRITE),
                "deletable_data_types": allowed_types(DELETE),
                "configured_scopes": SCOPES + GOOGLE_WRITES if runtime.oauth else SCOPES,
                "supported_data_types": len(CATALOG),
                "historical_coverage": "Check the requested type and period with query_data",
            }

        return await invoke("get_data_status", ctx, run)

    @mcp.tool(annotations=ro)
    async def query_data(
        ctx: Context,
        data_type: str,
        start: str | None = None,
        end: str | None = None,
        mode: str = "auto",
        page_size: int = 100,
        source: str | None = None,
        window_seconds: int = 3600,
    ) -> dict:
        """Read any catalog type. Modes: auto, list, reconcile, dailyRollup, rollup.
        start inclusive/end exclusive: YYYY-MM-DD civil dates, or timezone-aware timestamps where supported.
        Sleep selects sessions by END date. Daily metrics require dates. rollup requires timestamps;
        dailyRollup requires dates. Food catalogs have no date filter. auto prefers reconcile.
        Follow next_cursor with next_page, including when a page is empty. Unit fields are preserved.
        Source: all-sources, google-wearables, google-sources or self-sources; omit unless needed.
        """
        return await invoke(
            "query_data",
            ctx,
            lambda c: runtime.service.query(
                c,
                name=data_type,
                start=start,
                end=end,
                mode=mode,
                page_size=page_size,
                source=source,
                window_seconds=window_seconds,
            ),
        )

    @mcp.tool(annotations=ro)
    async def next_page(ctx: Context, cursor: str) -> dict:
        """Continue a query using its opaque, user-bound next_cursor. Cursors expire after 24 hours."""
        return await invoke("next_page", ctx, lambda c: runtime.service.next_page(c, cursor))

    @mcp.tool(annotations=ro)
    async def get_record(ctx: Context, data_type: str, record_id: str) -> dict:
        """Get a complete individual record for catalog types supporting get. Use the final ID segment of its name."""
        return await invoke(
            "get_record",
            ctx,
            lambda c: runtime.service.get_record(c, data_type, record_id),
        )

    @mcp.tool(annotations=ro)
    async def get_sleep(ctx: Context, start: str, end: str, page_size: int = 25) -> dict:
        """Get reconciled sleep sessions and stages, selected by session END date/time. End is exclusive."""
        return await invoke(
            "get_sleep",
            ctx,
            lambda c: runtime.service.query(
                c, name="sleep", start=start, end=end, page_size=page_size
            ),
        )

    @mcp.tool(annotations=ro)
    async def get_workouts(ctx: Context, start: str, end: str, page_size: int = 25) -> dict:
        """Get reconciled workouts within civil date bounds. Routes are fetched separately on explicit request."""
        return await invoke(
            "get_workouts",
            ctx,
            lambda c: runtime.service.query(
                c, name="exercise", start=start, end=end, page_size=page_size
            ),
        )

    @mcp.tool(annotations=ro)
    async def get_health_summary(ctx: Context, start: str, end: str) -> dict:
        """Start here for general health or daily overviews. Use civil dates, end exclusive.
        Include logged nutrition (calories and macros), hydration, total and active calories burned,
        steps, distance, active zone minutes, weight, body fat, resting HR, HRV, SpO2, respiratory
        rate, sleep temperature, sleep and workouts when available. For individual meals use
        query_data with data_type="nutrition-log" and mode="reconcile".
        Follow each metric's next_cursor. Missing records and errors do not imply zero.
        No clinical diagnosis or reference ranges are calculated.
        """
        return await invoke(
            "get_health_summary", ctx, lambda c: runtime.service.summary(c, start, end)
        )

    @mcp.tool(
        annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=True)
    )
    async def export_data(
        ctx: Context,
        data_type: str | None = None,
        start: str | None = None,
        end: str | None = None,
        mode: str = "auto",
        export_id: str | None = None,
        max_pages: int = 10,
    ) -> dict:
        """Export records into a private JSONL file on the server. Reads Google only; writes local storage.
        Continue large exports by calling again with export_id until complete=true. A batch uses at most
        20 pages. Download via the returned path with your MCP Authorization header, outside model context.
        Continuations must run within 24 hours of the previous batch.
        """
        return await invoke(
            "export_data",
            ctx,
            lambda c: runtime.service.export(c, data_type, start, end, mode, export_id, max_pages),
        )

    @mcp.tool(
        annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=True)
    )
    async def export_workout_route(ctx: Context, exercise_id: str) -> dict:
        """Explicitly export a workout's TCX (may include sensitive GPS coordinates) to a private server file.
        Requires activity and location permissions as enforced by Google. Download with MCP authentication.
        """
        return await invoke(
            "export_workout_route", ctx, lambda c: runtime.service.route(c, exercise_id)
        )

    @mcp.tool(annotations=ro)
    async def read_export(
        ctx: Context, export_id: str, offset: int = 0, max_bytes: int = 32000
    ) -> dict:
        """Read your completed JSONL/TCX export, including GPS when requested.
        This sends private export contents into model context. Follow next_offset until complete.
        Offsets are byte positions; only use zero or a returned next_offset.
        """

        async def run(caller):
            return runtime.service.read_export(caller, export_id, offset, max_bytes)

        return await invoke("read_export", ctx, run)

    if runtime.oauth:
        from .writes import register_writes

        register_writes(mcp, runtime, invoke)
    return mcp
