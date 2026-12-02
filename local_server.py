"""Zero-dependency local HTTP + API server backed by SQLite (observer.db).
Run: python3 local_server.py --port 8000
"""
import argparse
from datetime import datetime, timedelta, timezone
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import re
import threading
import time
from urllib.parse import parse_qs, unquote, urlparse

from collector import run_all
from config import ORGS, PEOPLE, SOURCES
from db import connect
from ranges import RANGES, window_bounds

HERE = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(HERE, "static")
PEOPLE_META = {p["slug"]: p for p in PEOPLE}
SCRAPE_INTERVAL_SECONDS = max(3600, min(7200, int(os.environ.get("SCRAPE_INTERVAL_SECONDS", "3600"))))

_SCRAPE_LOCK = threading.Lock()
_SCRAPE_STATE = {
    "running": False,
    "started_at": None,
    "finished_at": None,
    "next_run_at": None,
    "interval_seconds": SCRAPE_INTERVAL_SECONDS,
    "total_sources": len(SOURCES),
    "completed_sources": 0,
    "current_source": None,
    "items_found": 0,
    "items_new": 0,
    "sources": [
        {"name": s["name"], "category": s["category"], "status": "idle", "items_found": 0, "items_new": 0, "duration_ms": 0, "error": None}
        for s in SOURCES
    ],
}


def _ensure_seed(db):
    for p in PEOPLE:
        db.execute(
            "INSERT INTO people VALUES(?,?,?) ON CONFLICT(slug) DO UPDATE SET name=excluded.name,known_for=excluded.known_for",
            (p["slug"], p["name"], p["known_for"]),
        )
    for o in ORGS:
        db.execute(
            "INSERT INTO organizations VALUES(?,?,?) ON CONFLICT(slug) DO UPDATE SET name=excluded.name,org_type=excluded.org_type",
            (o["slug"], o["name"], o["org_type"]),
        )
    for s in SOURCES:
        db.execute("INSERT OR IGNORE INTO sources(name,url,category) VALUES(?,?,?)", (s["name"], s["url"], s["category"]))
    db.commit()


def _range_clause(rng: str, tz: str):
    start, end = window_bounds(rng, tz)
    clauses, params = ["published_at IS NOT NULL"], []
    if start:
        clauses.append("published_at >= ?")
        params.append(start)
    if end:
        clauses.append("published_at < ?")
        params.append(end)
    return clauses, params


def _start_scrape():
    with _SCRAPE_LOCK:
        if _SCRAPE_STATE["running"]:
            return False
        _SCRAPE_STATE.update({
            "running": True,
            "started_at": datetime.now(timezone.utc).isoformat(),
            "finished_at": None,
            "total_sources": len(SOURCES),
            "completed_sources": 0,
            "current_source": SOURCES[0]["name"] if SOURCES else None,
            "items_found": 0,
            "items_new": 0,
            "sources": [
                {"name": s["name"], "category": s["category"], "status": "queued", "items_found": 0, "items_new": 0, "duration_ms": 0, "error": None}
                for s in SOURCES
            ],
        })

    def _worker():
        def on_progress(phase, idx, payload):
            with _SCRAPE_LOCK:
                if phase == "start":
                    _SCRAPE_STATE["current_source"] = payload["name"]
                    _SCRAPE_STATE["sources"][idx]["status"] = "scraping"
                elif phase == "done":
                    _SCRAPE_STATE["sources"][idx] = payload
                    _SCRAPE_STATE["completed_sources"] = idx + 1
                    _SCRAPE_STATE["items_found"] = sum(x["items_found"] for x in _SCRAPE_STATE["sources"])
                    _SCRAPE_STATE["items_new"] = sum(x["items_new"] for x in _SCRAPE_STATE["sources"])

        try:
            run_all(progress_cb=on_progress)
        finally:
            now = datetime.now(timezone.utc)
            with _SCRAPE_LOCK:
                _SCRAPE_STATE["running"] = False
                _SCRAPE_STATE["current_source"] = None
                _SCRAPE_STATE["finished_at"] = now.isoformat()
                _SCRAPE_STATE["next_run_at"] = (now + timedelta(seconds=SCRAPE_INTERVAL_SECONDS)).isoformat()
                _SCRAPE_STATE["interval_seconds"] = SCRAPE_INTERVAL_SECONDS

    threading.Thread(target=_worker, daemon=True).start()
    return True


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        return

    def _json(self, data, status=200):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _file(self, path, ctype):
        with open(path, "rb") as fh:
            data = fh.read()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        path = urlparse(self.path).path
        if path == "/api/v1/scrape":
            return self._json({"error": "manual scrape disabled; automated schedule active", "interval_seconds": SCRAPE_INTERVAL_SECONDS}, 403)
        return self._json({"error": "not found"}, 404)

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        qs = {k: v[0] for k, v in parse_qs(parsed.query).items()}

        if path in ("/", "/index.html"):
            return self._file(os.path.join(STATIC_DIR, "index.html"), "text/html; charset=utf-8")
        if path == "/mascot.png" and os.path.exists(os.path.join(STATIC_DIR, "mascot.png")):
            return self._file(os.path.join(STATIC_DIR, "mascot.png"), "image/png")
        if path == "/feed.json" and os.path.exists(os.path.join(STATIC_DIR, "feed.json")):
            return self._file(os.path.join(STATIC_DIR, "feed.json"), "application/json; charset=utf-8")

        db = connect()
        _ensure_seed(db)
        try:
            tz = qs.get("tz", "Asia/Dhaka")
            if path == "/api/v1/articles":
                rng = qs.get("range", "today")
                w, p = _range_clause(rng, tz)
                for col, key in (("topic", "topic"), ("publisher", "source"), ("category", "category")):
                    if qs.get(key):
                        w.append(f"{col} = ?")
                        p.append(qs[key])
                if qs.get("q"):
                    like = f"%{qs['q'].strip()}%"
                    w.append("(title LIKE ? OR description LIKE ?)")
                    p.extend([like, like])
                if qs.get("person"):
                    w.append("id IN (SELECT article_id FROM article_people WHERE person_slug=?)")
                    p.append(qs["person"])
                if qs.get("org"):
                    w.append("id IN (SELECT article_id FROM article_orgs WHERE org_slug=?)")
                    p.append(qs["org"])
                if qs.get("author"):
                    w.append("id IN (SELECT article_id FROM article_authors WHERE name=?)")
                    p.append(qs["author"])
                lim = min(int(qs.get("limit", "100")), 200)
                p.append(lim)
                items = [
                    dict(r)
                    for r in db.execute(
                        f"SELECT CAST(id AS TEXT) AS id, original_url, title, description, publisher, category, published_at, topic "
                        f"FROM articles WHERE {' AND '.join(w)} ORDER BY published_at DESC LIMIT ?",
                        p,
                    )
                ]
                for item in items:
                    aid = int(item["id"])
                    item["authors"] = [r["name"] for r in db.execute("SELECT name FROM article_authors WHERE article_id=?", (aid,))]
                    item["people"] = [
                        dict(r)
                        for r in db.execute(
                            "SELECT p.slug, p.name, ap.evidence FROM article_people ap JOIN people p ON p.slug=ap.person_slug WHERE ap.article_id=?",
                            (aid,),
                        )
                    ]
                return self._json(items)

            if path == "/api/v1/buckets":
                out = {}
                for r in RANGES:
                    w, p = _range_clause(r, tz)
                    out[r] = db.execute(f"SELECT COUNT(*) FROM articles WHERE {' AND '.join(w)}", p).fetchone()[0]
                return self._json(out)

            if path == "/api/v1/topics":
                w, p = _range_clause(qs.get("range", "today"), tz)
                rows = [dict(r) for r in db.execute(f"SELECT topic, COUNT(*) n FROM articles WHERE {' AND '.join(w)} GROUP BY topic ORDER BY n DESC", p)]
                return self._json(rows)

            if path == "/api/v1/people":
                curated = [
                    dict(r)
                    for r in db.execute(
                        "SELECT p.slug, p.name, p.known_for, COUNT(ap.article_id) n, "
                        "SUM(CASE WHEN ap.evidence='author' THEN 1 ELSE 0 END) authored "
                        "FROM people p LEFT JOIN article_people ap ON ap.person_slug=p.slug "
                        "GROUP BY p.slug ORDER BY authored DESC, n DESC, p.name"
                    )
                ]
                for row in curated:
                    meta = PEOPLE_META.get(row["slug"], {})
                    row["role"] = meta.get("role", "Researcher / Leader")
                    row["sector"] = meta.get("sector", "research")
                frequent = [
                    dict(r)
                    for r in db.execute("SELECT name, COUNT(*) n FROM article_authors GROUP BY name ORDER BY n DESC, name LIMIT 40")
                ]
                return self._json({"curated": curated, "frequent": frequent})

            if path.startswith("/api/v1/people/"):
                slug = unquote(path.split("/api/v1/people/", 1)[1])
                row = db.execute("SELECT slug, name, known_for FROM people WHERE slug=?", (slug,)).fetchone()
                if not row:
                    return self._json({"error": "not found"}, 404)
                out = dict(row)
                meta = PEOPLE_META.get(out["slug"], {})
                out["role"] = meta.get("role", "Researcher / Leader")
                out["sector"] = meta.get("sector", "research")
                return self._json(out)

            if path == "/api/v1/organizations":
                rows = [
                    dict(r)
                    for r in db.execute(
                        "SELECT o.slug, o.name, o.org_type, COUNT(ao.article_id) n "
                        "FROM organizations o LEFT JOIN article_orgs ao ON ao.org_slug=o.slug "
                        "GROUP BY o.slug ORDER BY n DESC, o.name"
                    )
                ]
                return self._json(rows)

            if path.startswith("/api/v1/organizations/"):
                slug = unquote(path.split("/api/v1/organizations/", 1)[1])
                row = db.execute("SELECT slug, name, org_type FROM organizations WHERE slug=?", (slug,)).fetchone()
                return self._json(dict(row)) if row else self._json({"error": "not found"}, 404)

            if path == "/api/v1/sources":
                rows = [
                    dict(r)
                    for r in db.execute("SELECT name, category, last_success_at, last_checked_at, failure_count, last_error FROM sources ORDER BY name")
                ]
                return self._json(rows)

            if path == "/api/v1/health":
                return self._json({"ok": True})

            if path == "/api/v1/scrape/status":
                with _SCRAPE_LOCK:
                    snap = json.loads(json.dumps(_SCRAPE_STATE))
                if not snap["running"] and snap["started_at"] is None:
                    recent = {}
                    for r in db.execute(
                        "SELECT source_name, status, items_found, items_new, response_status, duration_ms, error_message "
                        "FROM source_runs ORDER BY id DESC LIMIT 50"
                    ):
                        recent.setdefault(r["source_name"], dict(r))
                    for item in snap["sources"]:
                        if item["name"] in recent:
                            r = recent[item["name"]]
                            item.update({
                                "status": r["status"],
                                "items_found": r["items_found"],
                                "items_new": r["items_new"],
                                "response_status": r["response_status"],
                                "duration_ms": r["duration_ms"],
                                "error": r["error_message"],
                            })
                    snap["completed_sources"] = sum(1 for x in snap["sources"] if x["status"] != "idle")
                    snap["items_found"] = sum(x["items_found"] for x in snap["sources"])
                    snap["items_new"] = sum(x["items_new"] for x in snap["sources"])
                return self._json(snap)

            return self._json({"error": "not found"}, 404)
        finally:
            db.close()


def _bootstrap_db():
    db = connect()
    try:
        _ensure_seed(db)
        cnt = db.execute("SELECT COUNT(*) FROM articles").fetchone()[0]
        feed_path = os.path.join(STATIC_DIR, "feed.json")
        if cnt == 0 and os.path.exists(feed_path):
            with open(feed_path, "r", encoding="utf-8") as fh:
                snap = json.load(fh)
            now = snap.get("generated_at") or datetime.now(timezone.utc).isoformat()
            for a in snap.get("articles", []):
                url = a.get("original_url")
                title = a.get("title")
                if not url or not title:
                    continue
                th = hashlib.sha1(re.sub(r"\W+", " ", title.lower()).strip().encode()).hexdigest()
                cur = db.execute(
                    "INSERT OR IGNORE INTO articles(canonical_url,original_url,title,description,publisher,category,"
                    "published_at,discovered_at,topic,title_hash) VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (url, url, title, a.get("description", ""), a.get("publisher", ""), a.get("category", "news"),
                     a.get("published_at"), now, a.get("topic", "General"), th),
                )
                if cur.rowcount:
                    aid = cur.lastrowid
                    for name in a.get("authors", []):
                        db.execute("INSERT OR IGNORE INTO article_authors VALUES(?,?)", (aid, name))
                    for p in a.get("people", []):
                        db.execute("INSERT OR IGNORE INTO article_people VALUES(?,?,?)", (aid, p["slug"], p.get("evidence", "mentioned")))
                    for org_slug in a.get("orgs", []):
                        db.execute("INSERT OR IGNORE INTO article_orgs VALUES(?,?,?)", (aid, org_slug, "mentioned"))
            db.commit()
    finally:
        db.close()


def _hourly_scrape_loop(interval_seconds: int = SCRAPE_INTERVAL_SECONDS):
    wait_s = max(3600, min(7200, int(interval_seconds)))
    while True:
        _start_scrape()
        time.sleep(wait_s)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default=os.environ.get("HOST", "127.0.0.1"))
    ap.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8000")))
    ap.add_argument("--auto-scrape", action="store_true", default=os.environ.get("AUTO_SCRAPE") == "1")
    args = ap.parse_args()
    _bootstrap_db()
    if args.auto_scrape:
        threading.Thread(target=_hourly_scrape_loop, daemon=True).start()
    srv = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"AI Observer running on http://{args.host}:{args.port}")
    srv.serve_forever()


if __name__ == "__main__":
    main()
