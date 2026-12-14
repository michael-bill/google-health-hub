"""Narrow MCP inputs for manually logged Google Health records."""

import re
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

from mcp.server.fastmcp import Context, FastMCP
from mcp.types import ToolAnnotations
from pydantic import Field

from .catalog import DELETE
from .errors import HealthError

Timestamp = Annotated[
    str, Field(description="ISO 8601 timestamp with UTC offset, e.g. 2026-03-16T08:15:00+03:00")
]
Amount = Annotated[float, Field(strict=True, ge=0, le=100000, allow_inf_nan=False)]
ServingName = Annotated[str, Field(min_length=1, max_length=200)]
Meal = Literal["BREAKFAST", "LUNCH", "DINNER", "SNACK"]
LoggedType = Literal["weight", "body-fat", "hydration-log", "nutrition-log", "exercise", "sleep"]
RecordId = Annotated[
    str, Field(pattern=r"^[a-zA-Z0-9_-]{1,256}$", description="ID returned by log_*")
]


def timestamp(raw: str) -> datetime:
    try:
        value = datetime.fromisoformat(raw)
        offset = value.utcoffset()
        if offset is None or offset.total_seconds() % 60 or abs(offset) > timedelta(hours=14):
            raise ValueError
        value.astimezone(UTC)
        return value
    except (ValueError, OverflowError):
        raise HealthError("USE_TIMESTAMP_WITH_TIMEZONE") from None


def physical(value: datetime) -> str:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def offset(value: datetime) -> str:
    return f"{int(value.utcoffset().total_seconds())}s"


def sample(at: str) -> dict:
    value = timestamp(at)
    return {"physicalTime": physical(value), "utcOffset": offset(value)}


def interval(start: str, end: str | None = None) -> dict:
    a = timestamp(start)
    b = timestamp(end) if end is not None else a + timedelta(seconds=1)
    if a >= b:
        raise HealthError("END_MUST_FOLLOW_START")
    return {
        "startTime": physical(a),
        "startUtcOffset": offset(a),
        "endTime": physical(b),
        "endUtcOffset": offset(b),
    }


def register_writes(mcp: FastMCP, runtime) -> None:
    write = ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=True)

    async def create(ctx, tool, name, field, build):
        async def run(caller):
            point = {"dataSource": {"recordingMethod": "MANUAL"}, field: build()}
            return await runtime.service.create(caller, name, point)

        return await runtime.invoke(tool, ctx, run, write_type=name)

    @mcp.tool(annotations=write)
    async def log_weight(
        ctx: Context, at: Timestamp, kg: Annotated[float, Field(strict=True, gt=0, le=1000)]
    ) -> dict:
        """Add one measured weight in kilograms at the specified time. Body fat is separate."""
        return await create(
            ctx,
            "log_weight",
            "weight",
            "weight",
            lambda: {"sampleTime": sample(at), "weightGrams": kg * 1000},
        )

    @mcp.tool(annotations=write)
    async def log_body_fat(
        ctx: Context, at: Timestamp, percent: Annotated[float, Field(strict=True, ge=0, le=100)]
    ) -> dict:
        """Log a measured body fat percentage. Pass 18.2 for 18.2%, never infer it from weight."""
        return await create(
            ctx,
            "log_body_fat",
            "body-fat",
            "bodyFat",
            lambda: {"sampleTime": sample(at), "percentage": percent},
        )

    @mcp.tool(annotations=write)
    async def log_water(
        ctx: Context,
        at: Timestamp,
        milliliters: Annotated[float, Field(strict=True, gt=0, le=100000)],
    ) -> dict:
        """Add one drink in milliliters. Use the amount just consumed, not the daily total."""
        return await create(
            ctx,
            "log_water",
            "hydration-log",
            "hydrationLog",
            lambda: {
                "interval": interval(at),
                "amountConsumed": {"milliliters": milliliters, "userProvidedUnit": "MILLILITER"},
            },
        )

    @mcp.tool(annotations=write)
    async def log_meal(
        ctx: Context,
        at: Timestamp,
        food: ServingName,
        meal_type: Meal,
        kcal: Amount,
        protein_g: Amount,
        fat_g: Amount,
        carbs_g: Amount,
    ) -> dict:
        """Add one food or meal with totals for the portion eaten. Ask the user to confirm
        estimates first. Never substitute zero for missing nutrients. This entry cannot be edited.
        """

        def meal():
            if not food.strip():
                raise HealthError("FOOD_NAME_REQUIRED")
            return {
                "interval": interval(at),
                "foodDisplayName": food.strip(),
                "mealType": meal_type,
                "energy": {"kcal": kcal},
                "totalCarbohydrate": {"grams": carbs_g},
                "totalFat": {"grams": fat_g},
                "nutrients": [{"nutrient": "PROTEIN", "quantity": {"grams": protein_g}}],
            }

        return await create(ctx, "log_meal", "nutrition-log", "nutritionLog", meal)

    @mcp.tool(annotations=write)
    async def log_workout(
        ctx: Context,
        start: Timestamp,
        end: Timestamp,
        exercise_type: str,
        distance_m: Annotated[float, Field(strict=True, ge=0, allow_inf_nan=False)] | None = None,
        kcal: Amount | None = None,
        display_name: ServingName | None = None,
    ) -> dict:
        """Add a completed workout after checking get_workouts for duplicates. Use a Google
        exercise enum such as RUNNING, WALKING, BIKING, STRENGTH_TRAINING or OTHER with
        display_name. Omit unknown distance (meters) and calories. Don't estimate telemetry.
        """

        def exercise():
            kind = exercise_type.upper()
            if not re.fullmatch("[A-Z][A-Z0-9_]{0,80}", kind) or kind.endswith("_UNSPECIFIED"):
                raise HealthError("INVALID_EXERCISE_TYPE")
            if kind == "OTHER" and not (display_name or "").strip():
                raise HealthError("EXERCISE_NAME_REQUIRED")
            metrics = {}
            if distance_m is not None:
                metrics["distanceMillimeters"] = distance_m * 1000
            if kcal is not None:
                metrics["caloriesKcal"] = kcal
            return {
                "interval": interval(start, end),
                "exerciseType": kind,
                "displayName": display_name or kind.replace("_", " ").title(),
                "metricsSummary": metrics,
            }

        return await create(ctx, "log_workout", "exercise", "exercise", exercise)

    @mcp.tool(annotations=write)
    async def log_sleep(ctx: Context, start: Timestamp, end: Timestamp) -> dict:
        """Add a completed sleep interval only. Check get_sleep by wake date first to avoid
        duplicates. Include both dates for overnight sleep. No sleep stages are inferred.
        """
        return await create(
            ctx, "log_sleep", "sleep", "sleep", lambda: {"interval": interval(start, end)}
        )

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=True))
    async def preview_delete(ctx: Context, data_type: LoggedType, record_id: RecordId) -> dict:
        """Review one entry logged by this server for the current account. Show its values
        and time to the user and ask for confirmation. Keep review_id for delete_record.
        A new preview replaces the previous review and expires in five minutes.
        """
        return await runtime.invoke(
            "preview_delete",
            ctx,
            lambda c: runtime.service.preview_delete(c, data_type, record_id),
            write_type=data_type,
            operation=DELETE,
        )

    @mcp.tool(
        annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=True, openWorldHint=True)
    )
    async def delete_record(
        ctx: Context,
        data_type: LoggedType,
        record_id: RecordId,
        review_id: Annotated[str, Field(pattern=r"^[a-zA-Z0-9_-]{32}$")],
        confirmed: Annotated[bool, Field(strict=True)],
    ) -> dict:
        """Permanently delete the single previewed Google Health entry. Only set confirmed
        to true after the user explicitly confirms this exact preview. Never retry an
        unconfirmed deletion. This does not remove any previously exported copies.
        """

        async def run(caller):
            if not confirmed:
                raise HealthError("DELETE_CONFIRMATION_REQUIRED")
            return await runtime.service.delete(caller, data_type, record_id, review_id)

        return await runtime.invoke(
            "delete_record", ctx, run, write_type=data_type, operation=DELETE
        )
