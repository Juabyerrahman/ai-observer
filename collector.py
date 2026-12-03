"""Collects feeds into SQLite using feedparser/requests or Python stdlib fallbacks.
    python3 collector.py          one pass
    python3 collector.py --loop   every 60 minutes
"""
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
import gzip
import hashlib
from html import unescape
import json
import logging
import os
import re
import sys
import time
from urllib.error import HTTPError
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
import urllib.request
import xml.etree.ElementTree as ET

try:
    import feedparser
except ImportError:
    feedparser = None

try:
    import requests
except ImportError:
    requests = None

from config import ORGS, PEOPLE, SOURCES, TOPICS
from db import connect
from ranges import RANGES, window_bounds

log = logging.getLogger("collector")
UA = "AIObserver/0.1 (personal news reader)"
TRACK = re.compile(r"^(utm_|fbclid|gclid|mc_|ref$|source$)", re.I)
SCRAPE_INTERVAL_SECONDS = max(3600, min(7200, int(os.environ.get("SCRAPE_INTERVAL_SECONDS", "3600"))))


def _rx(kws):
    return re.compile(r"\b(" + "|".join(re.escape(k.rstrip("*")) + ("" if k.endswith("*") else r"\b") for k in kws) + ")", re.I)


TOPIC_RX = {t: _rx(k) for t, k in TOPICS.items()}
PEOPLE_META = {p["slug"]: p for p in PEOPLE}
PEOPLE_ALIASES = {p["slug"]: {a.lower() for a in [p["name"], *p.get("aliases", [])]} for p in PEOPLE}
PEOPLE_RX = {
    p["slug"]: re.compile(r"(?<!\w)(?:" + "|".join(re.escape(a) for a in [p["name"], *p.get("aliases", [])]) + r")(?!\w)", re.I)
    for p in PEOPLE
}
SOURCE_BY = {s["name"]: s["by"] for s in SOURCES if s.get("by")}
ORG_RX = {o["slug"]: re.compile(r"\b(" + "|".join(map(re.escape, o["match"])) + r")\b", re.I) for o in ORGS}


def canon(url):
    p = urlsplit(url.strip())
    q = [(k, v) for k, v in parse_qsl(p.query) if not TRACK.match(k)]
    return urlunsplit((p.scheme.lower(), p.netloc.lower(), p.path.rstrip("/") or "/", urlencode(q), ""))


def clean(t, n=420):
    t = unescape(re.sub(r"<[^>]+>", " ", t or ""))
    t = re.sub(r"^.*?Abstract:\s*", "", t, flags=re.S)
    t = re.sub(r"\s+", " ", t).strip()
    return t if len(t) <= n else t[:n].rsplit(" ", 1)[0] + "…"


def classify(title, desc):
    best, top = "General", 0
    for topic, rx in TOPIC_RX.items():
        s = 3 * len(rx.findall(title)) + len(rx.findall(desc))
        if s > top:
            best, top = topic, s
    return best


def published(e):
    for k in ("published_parsed", "updated_parsed"):
        if e.get(k):
            return datetime(*e[k][:6], tzinfo=timezone.utc).isoformat()
    return None


def author_names(e):
    raw = [a.get("name", "") for a in e.get("authors", [])] or [e.get("author", "")]
    out = []
    for r in raw:
        cleaned = re.sub(r",?\s*\bPh\.?D\.?\b", "", clean(r, 300), flags=re.I)
        for n in re.split(r",| and ", cleaned):
            n = n.strip()
            if 2 < len(n) < 60 and n not in out:
                out.append(n)
    return out[:12]


def _parse_date_tuple(raw_date):
    if not raw_date:
        return None
    s = raw_date.strip()
    try:
        dt = parsedate_to_datetime(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).timetuple()
    except Exception:
        pass
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).timetuple()
    except Exception:
        return None


def _child_text(el, names):
    for child in el:
        local = child.tag.rsplit("}", 1)[-1]
        if local in names and child.text and child.text.strip():
            return child.text.strip()
    return ""


def _parse_xml_feed(raw_bytes):
    """Stdlib RSS 2.0 / Atom / RDF parser producing feedparser-compatible entry dicts."""
    root = ET.fromstring(raw_bytes)
    entries = []
    atom_ns = "{http://www.w3.org/2005/Atom}"
    items = root.findall(".//item") or root.findall(f".//{atom_ns}entry") or root.findall(".//{http://purl.org/rss/1.0/}item")
    for el in items:
        link = ""
        for child in el:
            if child.tag.rsplit("}", 1)[-1] == "link":
                href = child.attrib.get("href")
                rel = child.attrib.get("rel", "alternate")
                if href and rel in ("alternate", ""):
                    link = href.strip()
                    break
                if not href and child.text and child.text.strip():
                    link = child.text.strip()
                    break
        if not link:
            link = _child_text(el, {"id", "guid"})
        authors = []
        for child in el:
            local = child.tag.rsplit("}", 1)[-1]
            if local == "author":
                name = _child_text(child, {"name"}) or (child.text or "").strip()
                if name:
                    authors.append({"name": name})
            elif local == "creator" and child.text and child.text.strip():
                authors.append({"name": child.text.strip()})
        pub_raw = _child_text(el, {"published", "pubDate", "date"})
        upd_raw = _child_text(el, {"updated"})
        entries.append({
            "title": _child_text(el, {"title"}),
            "link": link,
            "summary": _child_text(el, {"summary", "description", "encoded", "content"}),
            "authors": authors,
            "published_parsed": _parse_date_tuple(pub_raw),
            "updated_parsed": _parse_date_tuple(upd_raw),
        })
    return entries


def link_people(db, aid, text, names):
    low = {n.lower() for n in names}
    for p in PEOPLE:
        aliases = PEOPLE_ALIASES[p["slug"]]
        if low & aliases or any(any(a in n for a in aliases) for n in low):
            ev = "author"
        elif PEOPLE_RX[p["slug"]].search(text):
            ev = "mentioned"
        else:
            ev = None
        if ev:
            db.execute(
                "INSERT INTO article_people VALUES(?,?,?) "
                "ON CONFLICT(article_id, person_slug) DO UPDATE SET evidence="
                "CASE WHEN excluded.evidence='author' THEN 'author' ELSE article_people.evidence END",
                (aid, p["slug"], ev),
            )


def link_orgs(db, aid, text):
    for o in ORGS:
        if ORG_RX[o["slug"]].search(text):
            db.execute("INSERT OR IGNORE INTO article_orgs VALUES(?,?,?)", (aid, o["slug"], "mentioned"))


def save(db, s, e, now):
    url, title = e.get("link"), clean(e.get("title"), 220)
    if not url or not title:
        return 0
    c = canon(url)
    th = hashlib.sha1(re.sub(r"\W+", " ", title.lower()).strip().encode()).hexdigest()
    if db.execute("SELECT 1 FROM articles WHERE canonical_url=? OR title_hash=?", (c, th)).fetchone():
        return 0
    desc = clean(e.get("summary"))
    cur = db.execute(
        "INSERT INTO articles(canonical_url,original_url,title,description,publisher,category,"
        "published_at,discovered_at,topic,title_hash) VALUES(?,?,?,?,?,?,?,?,?,?)",
        (c, url, title, desc, s["name"], s["category"], published(e), now, classify(title, desc), th),
    )
    names = author_names(e)
    by = SOURCE_BY.get(s["name"])
    if by and by not in names:
        names = [by, *names]
    for n in names:
        db.execute("INSERT OR IGNORE INTO article_authors VALUES(?,?)", (cur.lastrowid, n))
    body = f"{title} {desc}"
    link_people(db, cur.lastrowid, body, names)
    link_orgs(db, cur.lastrowid, body)
    return 1


class _SimpleResponse:
    def __init__(self, status_code, content, headers):
        self.status_code = status_code
        self.content = content
        self.headers = headers


def _http_get(url, headers):
    if requests is not None:
        r = requests.get(url, headers=headers, timeout=20)
        if r.status_code == 304:
            return _SimpleResponse(304, b"", r.headers)
        r.raise_for_status()
        return _SimpleResponse(r.status_code, r.content, r.headers)

    req_headers = {**headers, "Accept-Encoding": "gzip"}
    req = urllib.request.Request(url, headers=req_headers)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            raw = resp.read()
            if resp.headers.get("Content-Encoding", "").lower() == "gzip":
                raw = gzip.decompress(raw)
            return _SimpleResponse(resp.status, raw, resp.headers)
    except HTTPError as err:
        if err.code == 304:
            return _SimpleResponse(304, b"", err.headers or {})
        raise


def fetch(db, s):
    row = db.execute("SELECT etag,last_modified FROM sources WHERE name=?", (s["name"],)).fetchone()
    h = {"User-Agent": UA}
    if row and row["etag"]:
        h["If-None-Match"] = row["etag"]
    if row and row["last_modified"]:
        h["If-Modified-Since"] = row["last_modified"]
    r = _http_get(s["url"], h)
    if r.status_code == 304:
        return [], r
    if feedparser is not None:
        feed = feedparser.parse(r.content)
        if feed.bozo and not feed.entries:
            raise ValueError("unparseable feed")
        return feed.entries, r
    return _parse_xml_feed(r.content), r


def run_source(db, s):
    t0 = time.time()
    started = datetime.now(timezone.utc).isoformat()
    db.execute("INSERT OR IGNORE INTO sources(name,url,category) VALUES(?,?,?)", (s["name"], s["url"], s["category"]))
    found = new = 0
    status_code = None
    err = None
    try:
        entries, r = fetch(db, s)
        status_code = r.status_code if r else None
        found = len(entries)
        new = sum(save(db, s, e, started) for e in entries)
        db.execute(
            "UPDATE sources SET last_checked_at=?,last_success_at=?,failure_count=0,last_error=NULL,"
            "etag=COALESCE(?,etag),last_modified=COALESCE(?,last_modified) WHERE name=?",
            (
                started,
                started,
                r.headers.get("ETag") if r else None,
                r.headers.get("Last-Modified") if r else None,
                s["name"],
            ),
        )
    except Exception as ex:
        err = str(ex)[:300]
        db.execute(
            "UPDATE sources SET last_checked_at=?,failure_count=failure_count+1,last_error=? WHERE name=?",
            (started, err, s["name"]),
        )
        log.warning("%s failed: %s", s["name"], ex)
    finished = datetime.now(timezone.utc).isoformat()
    duration_ms = int((time.time() - t0) * 1000)
    db.execute(
        "INSERT INTO source_runs(source_name,started_at,finished_at,status,items_found,items_new,response_status,duration_ms,error_message) "
        "VALUES(?,?,?,?,?,?,?,?,?)",
        (s["name"], started, finished, "error" if err else "ok", found, new, status_code, duration_ms, err),
    )
    db.commit()
    return {"name": s["name"], "category": s["category"], "status": "error" if err else "ok",
            "items_found": found, "items_new": new, "response_status": status_code,
            "duration_ms": duration_ms, "error": err}


def export_static_feed(db):
    """Write a complete JSON snapshot so static hosts (GitHub Pages / Firebase) work offline & across all routes."""
    here = os.path.dirname(os.path.abspath(__file__))
    out_path = os.path.join(here, "static", "feed.json")

    counts = {}
    for rng in RANGES:
        start, end = window_bounds(rng, "Asia/Dhaka")
        w, p = ["published_at IS NOT NULL"], []
        if start:
            w.append("published_at >= ?")
            p.append(start)
        if end:
            w.append("published_at < ?")
            p.append(end)
        counts[rng] = db.execute(f"SELECT COUNT(*) FROM articles WHERE {' AND '.join(w)}", p).fetchone()[0]

    non_research = db.execute(
        "SELECT id, original_url, title, description, publisher, category, published_at, topic "
        "FROM articles WHERE published_at IS NOT NULL AND category != 'research' ORDER BY published_at DESC LIMIT 650"
    ).fetchall()
    research = db.execute(
        "SELECT id, original_url, title, description, publisher, category, published_at, topic "
        "FROM articles WHERE published_at IS NOT NULL AND category = 'research' ORDER BY published_at DESC LIMIT 450"
    ).fetchall()
    people_linked = db.execute(
        "SELECT a.id, a.original_url, a.title, a.description, a.publisher, a.category, a.published_at, a.topic "
        "FROM articles a WHERE a.published_at IS NOT NULL AND a.id IN ("
        "  SELECT id FROM ("
        "    SELECT ap.article_id AS id, ROW_NUMBER() OVER (PARTITION BY ap.person_slug ORDER BY a2.published_at DESC) AS rn "
        "    FROM article_people ap JOIN articles a2 ON a2.id = ap.article_id WHERE a2.published_at IS NOT NULL"
        "  ) WHERE rn <= 20"
        ")"
    ).fetchall()
    merged = {r["id"]: dict(r) for r in (*non_research, *research, *people_linked)}
    articles = sorted(merged.values(), key=lambda x: x["published_at"], reverse=True)

    for a in articles:
        a["authors"] = [r["name"] for r in db.execute("SELECT name FROM article_authors WHERE article_id=?", (a["id"],))]
        a["people"] = [
            dict(r)
            for r in db.execute(
                "SELECT p.slug, p.name, ap.evidence FROM article_people ap JOIN people p ON p.slug=ap.person_slug WHERE ap.article_id=?",
                (a["id"],),
            )
        ]
        a["orgs"] = [r["org_slug"] for r in db.execute("SELECT org_slug FROM article_orgs WHERE article_id=?", (a["id"],))]

    curated_people = [
        dict(r)
        for r in db.execute(
            "SELECT p.slug, p.name, p.known_for, COUNT(ap.article_id) n, "
            "SUM(CASE WHEN ap.evidence='author' THEN 1 ELSE 0 END) authored "
            "FROM people p LEFT JOIN article_people ap ON ap.person_slug=p.slug "
            "GROUP BY p.slug ORDER BY authored DESC, n DESC, p.name"
        )
    ]
    for row in curated_people:
        meta = PEOPLE_META.get(row["slug"], {})
        row["role"] = meta.get("role", "Researcher / Leader")
        row["sector"] = meta.get("sector", "research")
    frequent_authors = [
        dict(r)
        for r in db.execute("SELECT name, COUNT(*) n FROM article_authors GROUP BY name ORDER BY n DESC, name LIMIT 40")
    ]
    organizations = [
        dict(r)
        for r in db.execute(
            "SELECT o.slug, o.name, o.org_type, COUNT(ao.article_id) n "
            "FROM organizations o LEFT JOIN article_orgs ao ON ao.org_slug=o.slug "
            "GROUP BY o.slug ORDER BY n DESC, o.name"
        )
    ]
    sources = [dict(r) for r in db.execute("SELECT name, category, last_success_at, last_checked_at, failure_count, last_error FROM sources ORDER BY name")]
    recent_runs = {}
    for r in db.execute("SELECT source_name, status, items_found, items_new, response_status, duration_ms, error_message FROM source_runs ORDER BY id DESC LIMIT 80"):
        recent_runs.setdefault(r["source_name"], dict(r))

    scrape_sources = []
    for s in SOURCES:
        r = recent_runs.get(s["name"], {})
        scrape_sources.append({
            "name": s["name"],
            "category": s["category"],
            "status": r.get("status", "ok"),
            "items_found": r.get("items_found", 0),
            "items_new": r.get("items_new", 0),
            "response_status": r.get("response_status"),
            "duration_ms": r.get("duration_ms", 0),
            "error": r.get("error_message"),
        })

    now_utc = datetime.now(timezone.utc)
    payload = {
        "generated_at": now_utc.isoformat(),
        "counts": counts,
        "articles": articles,
        "people": {"curated": curated_people, "frequent": frequent_authors},
        "organizations": organizations,
        "sources": sources,
        "scrape_status": {
            "running": False,
            "finished_at": now_utc.isoformat(),
            "next_run_at": (now_utc + timedelta(seconds=SCRAPE_INTERVAL_SECONDS)).isoformat(),
            "interval_seconds": SCRAPE_INTERVAL_SECONDS,
            "total_sources": len(scrape_sources),
            "completed_sources": len(scrape_sources),
            "current_source": None,
            "items_found": sum(x["items_found"] for x in scrape_sources),
            "items_new": sum(x["items_new"] for x in scrape_sources),
            "sources": scrape_sources,
        },
    }
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False)


def _sync_entities(db):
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


def backfill_links(db):
    """Sync curated entities and link/reclassify existing articles cleanly."""
    _sync_entities(db)
    for row in db.execute("SELECT id, title, description, topic, publisher FROM articles").fetchall():
        aid = row["id"]
        title = row["title"] or ""
        desc = row["description"] or ""
        new_topic = classify(title, desc)
        if new_topic != row["topic"]:
            db.execute("UPDATE articles SET topic=? WHERE id=?", (new_topic, aid))
        body = f"{title} {desc}"
        names = [r["name"] for r in db.execute("SELECT name FROM article_authors WHERE article_id=?", (aid,))]
        by = SOURCE_BY.get(row["publisher"])
        if by and by not in names:
            names = [by, *names]
            db.execute("INSERT OR IGNORE INTO article_authors VALUES(?,?)", (aid, by))
        link_people(db, aid, body, names)
        link_orgs(db, aid, body)


def run_all(progress_cb=None):
    db = connect()
    _sync_entities(db)
    db.commit()
    total_new = 0
    results = []
    for idx, s in enumerate(SOURCES):
        if progress_cb:
            progress_cb("start", idx, s)
        res = run_source(db, s)
        results.append(res)
        total_new += res["items_new"]
        if progress_cb:
            progress_cb("done", idx, res)
        time.sleep(0.15)
    backfill_links(db)
    export_static_feed(db)
    db.commit()
    log.info("done: %d new articles", total_new)
    return {"items_new": total_new, "results": results}


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    while True:
        run_all()
        if "--loop" not in sys.argv:
            break
        time.sleep(SCRAPE_INTERVAL_SECONDS)
