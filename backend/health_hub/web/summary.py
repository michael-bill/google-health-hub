"""Project Google responses onto a small, read-only browser contract."""

import asyncio
import math
from datetime import date, datetime, timedelta

from health_hub.core.errors import HealthError
from health_hub.core.service import Caller, HealthService

# API data type, response field, dashboard key, source value, scale.
DAILY = {
    "steps": ("steps", "steps", "countSum", 1),
    "distance": ("distance", "distance", "millimetersSum", 1e-6),
    "total-calories": ("totalCalories", "burned", "kcalSum", 1),
    "active-energy-burned": ("activeEnergyBurned", "active", "kcalSum", 1),
    "daily-resting-heart-rate": ("dailyRestingHeartRate", "pulse", "beatsPerMinute", 1),
    "daily-heart-rate-variability": (
        "dailyHeartRateVariability",
        "hrv",
        "averageHeartRateVariabilityMilliseconds",
        1,
    ),
    "daily-oxygen-saturation": ("dailyOxygenSaturation", "oxygen", "averagePercentage", 1),
    "daily-respiratory-rate": ("dailyRespiratoryRate", "respiration", "breathsPerMinute", 1),
    "daily-sleep-temperature-derivations": (
        "dailySleepTemperatureDerivations",
        "temperature",
        "nightlyTemperatureCelsius",
        1,
    ),
    "weight": ("weight", "weight", "weightGrams", 0.001),
    "body-fat": ("bodyFat", "bodyFat", "percentage", 1),
}


def number(value, scale=1):
    if value is None:
        return None
    n = float(value) * scale
    if not math.isfinite(n):
        raise ValueError("Invalid measurement")
    return round(n, 4)


def local_time(interval, edge):
    utc = datetime.fromisoformat(interval[edge + "Time"])
    offset = int(interval.get(edge + "UtcOffset", "0s").removesuffix("s"))
    return utc + timedelta(seconds=offset)


def civil(value):
    return date(value["year"], value["month"], value["day"]).isoformat()


def add_point(rows, workouts, name, point):
    if name == "sleep":
        sleep = point["sleep"]
        interval = sleep["interval"]
        end = local_time(interval, "end")
        row = rows[end.date().isoformat()]
        info = sleep["summary"]
        minutes = number(info.get("minutesAsleep"))
        if minutes is None:
            return False
        row["sleep"] = row.get("sleep", 0) + minutes
        stages = row.setdefault("stages", {})
        for stage in info.get("stagesSummary", []):
            value = number(stage.get("minutes"))
            if value is not None:
                key = stage["type"]
                stages[key] = stages.get(key, 0) + value
        return True

    if name == "exercise":
        exercise = point["exercise"]
        start = local_time(exercise["interval"], "start")
        row = rows[start.date().isoformat()]
        details = exercise.get("metricsSummary", {})
        seconds = exercise.get("activeDuration")
        minutes = number(seconds.removesuffix("s"), 1 / 60) if seconds else None
        workouts.append(
            {
                "date": row["date"],
                "time": start.strftime("%H:%M"),
                "type": exercise.get("exerciseType", "OTHER"),
                "minutes": minutes,
                "distance": number(details.get("distanceMillimeters"), 1e-6),
                "kcal": number(details.get("caloriesKcal")),
                "pulse": number(details.get("averageHeartRateBeatsPerMinute")),
            }
        )
        row["sessions"] = row.get("sessions", 0) + 1
        if minutes is not None:
            row["training"] = row.get("training", 0) + minutes
        return True

    if name in DAILY:
        field, key, attr, factor = DAILY[name]
        obj = point[field]
        if "sampleTime" in obj:
            sample = obj["sampleTime"]
            day = civil(sample["civilTime"]["date"])
            row = rows[day]
            timestamp = datetime.fromisoformat(sample["physicalTime"])
            if timestamp < row.get("_" + key, timestamp):
                return True
            row["_" + key] = timestamp
        else:
            day = civil(obj["date"] if "date" in obj else point["civilStartTime"]["date"])
            row = rows[day]
        row[key] = number(obj.get(attr), factor)
        return row[key] is not None

    row = rows[civil(point["civilStartTime"]["date"])]
    if name == "active-zone-minutes":
        zones = point["activeZoneMinutes"]
        values = [
            number(zones.get(k))
            for k in ("sumInFatBurnHeartZone", "sumInCardioHeartZone", "sumInPeakHeartZone")
        ]
        if any(v is not None for v in values):
            row["zone"] = sum(v for v in values if v is not None)
            return True
    if name == "nutrition-log":
        nutrition = point["nutritionLog"]
        row["food"] = number(nutrition.get("energy", {}).get("kcalSum"))
        row["carbs"] = number(nutrition.get("totalCarbohydrate", {}).get("gramsSum"))
        row["fat"] = number(nutrition.get("totalFat", {}).get("gramsSum"))
        for nutrient in nutrition.get("nutrients", []):
            if nutrient.get("nutrient") == "PROTEIN":
                row["protein"] = number(nutrient.get("quantity", {}).get("gramsSum"))
        return True
    if name == "hydration-log":
        row["water"] = number(point["hydrationLog"]["amountConsumed"].get("millilitersSum"))
        return row["water"] is not None
    return False


async def dashboard_summary(service: HealthService, caller: Caller, last: date, days: int):
    first = last - timedelta(days=days - 1)
    end = last + timedelta(days=1)
    await service.check_identity(caller)
    summary = await service.summary(caller, first.isoformat(), end.isoformat())
    dates = [(first + timedelta(days=i)).isoformat() for i in range(days)]
    rows = {day: {"date": day} for day in dates}
    workouts = []
    partial = set()

    async def consume(name, page):
        # Bound upstream work even if a provider keeps returning empty pages.
        for index in range(8):
            if "error" in page:
                break
            for point in page["data"]:
                try:
                    if not add_point(rows, workouts, name, point):
                        partial.add(name)
                except (KeyError, ValueError, TypeError, AttributeError, OverflowError):
                    partial.add(name)
            if page["complete"]:
                return
            if index == 7 or not page.get("next_cursor"):
                break
            try:
                page = await service.next_page(caller, page["next_cursor"])
            except HealthError:
                break
        partial.add(name)

    async with asyncio.TaskGroup() as group:
        for name, page in summary["metrics"].items():
            group.create_task(consume(name, page))
    for row in rows.values():
        row.pop("_weight", None)
        row.pop("_bodyFat", None)
    return {
        "days": list(rows.values()),
        "workouts": sorted(workouts, key=lambda x: (x["date"], x["time"]), reverse=True),
        "partial": sorted(partial),
    }
