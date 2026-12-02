import hmac
import os
from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel
from sqlalchemy import text
from pgdb import engine, init
from ranges import RANGES, window_bounds
from tasks import collect, dispatch

app = FastAPI(title="AI Observer", docs_url="/api/docs")
HERE = os.path.dirname(os.path.abspath(__file__))
V = "/api/v1"


@app.on_event("startup")
def _start():
    init()


def rows(sql, **p):
    with engine.connect() as c:
        return [dict(r) for r in c.execute(text(sql), p).mappings()]


def _range_clause(rng: str, tz: str):
    start, end = window_bounds(rng, tz)
    clauses, params = ["published_at IS NOT NULL"], {}
    if start:
        clauses.append("published_at >= :win_start")
        params["win_start"] = start
    if end:
        clauses.append("published_at < :win_end")
        params["win_end"] = end
    return clauses, params


@app.get("/")
def index():
    return FileResponse(os.path.join(HERE, "static", "index.html"))


@app.get(V + "/articles")
def articles(
    rng: str = Query("today", alias="range"),
    tz: str = Query("Asia/Dhaka"),
    topic: str = "",
    source: str = "",
    q: str = "",
    person: str = "",
    org: str = "",
    author: str = "",
    category: str = "",
    limit: int = Query(100, le=200),
):
    w, p = _range_clause(rng, tz)
    p["lim"] = limit
    for col, v, k in (("topic", topic, "t"), ("publisher", source, "s"), ("category", category, "c")):
        if v:
            w.append(f"{col} = :{k}")
            p[k] = v
    if q:
        w.append("search @@ websearch_to_tsquery('english', :q)")
        p["q"] = q
    if person:
        w.append("id IN (SELECT article_id FROM article_people WHERE person_slug=:pe)")
        p["pe"] = person
    if org:
        w.append("id IN (SELECT article_id FROM article_orgs WHERE org_slug=:og)")
        p["og"] = org
    if author:
        w.append("id IN (SELECT article_id FROM article_authors WHERE name=:au)")
        p["au"] = author
    items = rows(
        f"SELECT id::text AS id, original_url, title, description, publisher, category, published_at, topic "
        f"FROM articles WHERE {' AND '.join(w)} ORDER BY published_at DESC LIMIT :lim",
        **p,
    )
    ids, au, pe = [i["id"] for i in items], [], []
    if ids:
        au = rows("SELECT article_id::text a, name FROM article_authors WHERE article_id = ANY(CAST(:ids AS uuid[]))", ids=ids)
        pe = rows(
            "SELECT ap.article_id::text a, p.slug, p.name, ap.evidence FROM article_people ap JOIN people p "
            "ON p.slug=ap.person_slug WHERE ap.article_id = ANY(CAST(:ids AS uuid[]))",
            ids=ids,
        )
    for i in items:
        i["authors"] = [x["name"] for x in au if x["a"] == i["id"]]
        i["people"] = [x for x in pe if x["a"] == i["id"]]
    return items


@app.get(V + "/buckets")
def buckets(tz: str = Query("Asia/Dhaka")):
    out = {}
    for rng in RANGES:
        w, p = _range_clause(rng, tz)
        out[rng] = rows(f"SELECT COUNT(*) n FROM articles WHERE {' AND '.join(w)}", **p)[0]["n"]
    return out


@app.get(V + "/topics")
def topics(rng: str = Query("today", alias="range"), tz: str = Query("Asia/Dhaka")):
    w, p = _range_clause(rng, tz)
    return rows(f"SELECT topic, COUNT(*) n FROM articles WHERE {' AND '.join(w)} GROUP BY topic ORDER BY n DESC", **p)


@app.get(V + "/people")
def people():
    return {
        "curated": rows(
            "SELECT p.slug,p.name,p.known_for,COUNT(ap.article_id) n,COUNT(*) FILTER (WHERE ap.evidence='author') authored "
            "FROM people p LEFT JOIN article_people ap ON ap.person_slug=p.slug GROUP BY p.slug ORDER BY authored DESC,n DESC,p.name"
        ),
        "frequent": rows("SELECT name, COUNT(*) n FROM article_authors GROUP BY name ORDER BY n DESC, name LIMIT 40"),
    }


@app.get(V + "/people/{slug}")
def person(slug: str):
    r = rows("SELECT slug,name,known_for FROM people WHERE slug=:s", s=slug)
    return r[0] if r else JSONResponse({"error": "not found"}, 404)


@app.get(V + "/organizations")
def orgs():
    return rows(
        "SELECT o.slug,o.name,o.org_type,COUNT(ao.article_id) n FROM organizations o "
        "LEFT JOIN article_orgs ao ON ao.org_slug=o.slug GROUP BY o.slug ORDER BY n DESC, o.name"
    )


@app.get(V + "/organizations/{slug}")
def org(slug: str):
    r = rows("SELECT slug,name,org_type FROM organizations WHERE slug=:s", s=slug)
    return r[0] if r else JSONResponse({"error": "not found"}, 404)


@app.get(V + "/sources")
def sources():
    return rows("SELECT name,category,last_success_at,last_checked_at,failure_count,last_error FROM sources ORDER BY name")


@app.post(V + "/scrape", dependencies=[Depends(admin)])
def scrape_trigger():
    all_ids = rows("SELECT id::text AS id FROM sources WHERE active")
    for row in all_ids:
        collect.delay(row["id"])
    return {"started": True, "queued": len(all_ids)}


@app.get(V + "/scrape/status")
def scrape_status():
    srcs = rows("SELECT name, category, health_status, last_checked_at, last_success_at, failure_count, last_error FROM sources ORDER BY name")
    recent = rows(
        "SELECT s.name, s.category, r.status, r.items_found, r.items_new, r.response_status, r.duration_ms, r.error_message "
        "FROM source_runs r JOIN sources s ON s.id=r.source_id ORDER BY r.started_at DESC LIMIT 30"
    )
    latest_by_name = {}
    for r in recent:
        latest_by_name.setdefault(r["name"], r)
    items = []
    for s in srcs:
        r = latest_by_name.get(s["name"], {})
        items.append({
            "name": s["name"],
            "category": s["category"],
            "status": r.get("status") or ("error" if s["failure_count"] else "idle"),
            "items_found": r.get("items_found", 0),
            "items_new": r.get("items_new", 0),
            "duration_ms": r.get("duration_ms", 0),
            "error": r.get("error_message") or s["last_error"],
        })
    return {
        "running": False,
        "total_sources": len(items),
        "completed_sources": len(items),
        "current_source": None,
        "items_found": sum(x["items_found"] for x in items),
        "items_new": sum(x["items_new"] for x in items),
        "sources": items,
    }


# ---- admin (X-Admin-Token header; disabled unless ADMIN_TOKEN is set) ----
def admin(x_admin_token: str = Header("")):
    tok = os.environ.get("ADMIN_TOKEN")
    if not tok:
        raise HTTPException(503, "ADMIN_TOKEN is not set")
    if not hmac.compare_digest(x_admin_token, tok):
        raise HTTPException(401, "bad token")


class NewSource(BaseModel):
    name: str
    url: str
    category: str = "news"
    source_type: str = "rss"
    polling_interval_minutes: int = 60
    priority: int = 5


class SourcePatch(BaseModel):
    url: str | None = None
    active: bool | None = None
    category: str | None = None
    polling_interval_minutes: int | None = None
    priority: int | None = None


def _http(u):
    if u and not u.startswith(("http://", "https://")):
        raise HTTPException(422, "url must be http(s)")


@app.get(V + "/admin/sources", dependencies=[Depends(admin)])
def a_sources():
    return rows("SELECT * FROM sources ORDER BY priority, name")


@app.post(V + "/admin/sources", dependencies=[Depends(admin)])
def a_add(s: NewSource):
    _http(s.url)
    return rows(
        "INSERT INTO sources(name,url,category,source_type,polling_interval_minutes,priority) "
        "VALUES(:name,:url,:category,:source_type,:polling_interval_minutes,:priority) RETURNING id::text",
        **s.model_dump(),
    )


@app.patch(V + "/admin/sources/{sid}", dependencies=[Depends(admin)])
def a_patch(sid: str, s: SourcePatch):
    f = {k: v for k, v in s.model_dump().items() if v is not None}
    if not f:
        raise HTTPException(422, "nothing to change")
    _http(f.get("url"))
    with engine.begin() as c:
        c.execute(text(f"UPDATE sources SET {', '.join(f'{k}=:{k}' for k in f)} WHERE id=:sid"), {**f, "sid": sid})
    return {"ok": True}


@app.post(V + "/admin/sources/{sid}/collect", dependencies=[Depends(admin)])
def a_collect(sid: str):
    collect.delay(sid)
    return {"queued": sid}


@app.get(V + "/admin/source-runs", dependencies=[Depends(admin)])
def a_runs(limit: int = Query(100, le=500)):
    return rows("SELECT r.*, s.name FROM source_runs r JOIN sources s ON s.id=r.source_id ORDER BY r.started_at DESC LIMIT :l", l=limit)


@app.get(V + "/admin/health", dependencies=[Depends(admin)])
def a_health():
    return {
        "sources": rows("SELECT health_status, COUNT(*) n FROM sources GROUP BY 1"),
        "new_articles_24h": rows("SELECT COUNT(*) n FROM articles WHERE discovered_at > now() - interval '24 hours'")[0]["n"],
        "stale_sources": rows("SELECT name FROM sources WHERE active AND (last_success_at IS NULL OR last_success_at < now() - interval '6 hours')"),
        "articles_without_date": rows("SELECT COUNT(*) n FROM articles WHERE published_at IS NULL")[0]["n"],
    }
