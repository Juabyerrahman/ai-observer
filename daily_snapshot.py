"""Summarize today's collected AI Observer items for automated hourly briefings."""
from datetime import datetime
import json
import sys

from db import connect
from ranges import RANGES, resolve_zone, window_bounds


def summarize(tz_name: str = "Asia/Dhaka", limit: int = 40):
    db = connect()
    tz = resolve_zone(tz_name)
    local_today = datetime.now(tz).strftime("%Y-%m-%d")
    counts = {}
    for rng in RANGES:
        start, end = window_bounds(rng, tz_name)
        w, p = ["published_at IS NOT NULL"], []
        if start:
            w.append("published_at >= ?")
            p.append(start)
        if end:
            w.append("published_at < ?")
            p.append(end)
        counts[rng] = db.execute(f"SELECT COUNT(*) FROM articles WHERE {' AND '.join(w)}", p).fetchone()[0]

    start, end = window_bounds("today", tz_name)
    news_rows = [
        dict(r)
        for r in db.execute(
            "SELECT id, original_url, title, description, publisher, category, published_at, topic "
            "FROM articles WHERE published_at >= ? AND published_at < ? AND category != 'research' "
            "ORDER BY published_at DESC LIMIT ?",
            (start, end, 25),
        )
    ]
    research_rows = [
        dict(r)
        for r in db.execute(
            "SELECT id, original_url, title, description, publisher, category, published_at, topic "
            "FROM articles WHERE published_at >= ? AND published_at < ? AND category = 'research' "
            "ORDER BY published_at DESC LIMIT ?",
            (start, end, max(15, limit - len(news_rows))),
        )
    ]
    rows = news_rows + research_rows
    sources = [
        dict(r)
        for r in db.execute(
            "SELECT name, failure_count, last_error FROM sources ORDER BY name"
        )
    ]
    return {
        "date": local_today,
        "timezone": tz_name,
        "counts": counts,
        "today_items": rows,
        "failing_sources": [s for s in sources if s["failure_count"]],
    }


if __name__ == "__main__":
    tz_arg = sys.argv[1] if len(sys.argv) > 1 else "Asia/Dhaka"
    print(json.dumps(summarize(tz_arg), ensure_ascii=False, indent=2))
