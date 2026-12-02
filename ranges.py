"""Timezone-aware time range windows for Today only, Yesterday, Past 7 days, and Past news."""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

RANGES = ("today", "yesterday", "week", "month", "past", "all")


def resolve_zone(tz_name: str | None = None):
    """Resolve an IANA timezone name with a safe Asia/Dhaka fallback."""
    for candidate in (tz_name, "Asia/Dhaka"):
        if not candidate:
            continue
        try:
            return ZoneInfo(candidate)
        except Exception:
            continue
    return timezone(timedelta(hours=6))


def window_bounds(rng: str, tz_name: str | None = None, now_utc: datetime | None = None) -> tuple[str | None, str | None]:
    """Return UTC ISO-8601 [start, end) strings matching calendar windows in tz_name."""
    tz = resolve_zone(tz_name)
    now = (now_utc or datetime.now(timezone.utc)).astimezone(tz)
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    tomorrow_start = today_start + timedelta(days=1)
    mapping = {
        "today": (today_start, tomorrow_start),
        "day": (today_start, tomorrow_start),
        "yesterday": (today_start - timedelta(days=1), today_start),
        "week": (today_start - timedelta(days=6), tomorrow_start),
        "month": (today_start - timedelta(days=29), tomorrow_start),
        "past": (None, today_start - timedelta(days=6)),
        "all": (None, None),
    }
    start, end = mapping.get(rng, mapping["today"])
    return (
        start.astimezone(timezone.utc).replace(microsecond=0).isoformat() if start else None,
        end.astimezone(timezone.utc).replace(microsecond=0).isoformat() if end else None,
    )
