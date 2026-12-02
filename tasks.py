"""Celery: Beat ticks every minute, dispatch() claims due sources, collect() fetches one source.
No LLM anywhere in this file, so an LLM outage cannot stop discovery."""
import hashlib, logging, os, re, time
from datetime import datetime, timezone
import feedparser, requests
from celery import Celery
from celery.signals import worker_init
from sqlalchemy import text
from collector import UA, author_names, canon, classify, clean, published   # pure helpers from v1
from pgdb import ORG_M, PEOPLE_M, engine, init

log = logging.getLogger(__name__)
app = Celery("aio", broker=os.environ.get("REDIS_URL", "redis://localhost:6379/0"))
app.conf.update(task_acks_late=True, worker_prefetch_multiplier=1,
                beat_schedule={"dispatch": {"task": "tasks.dispatch", "schedule": 60.0}})

@worker_init.connect
def _init(**_): init()

@app.task(name="tasks.dispatch")
def dispatch():
    # Atomic claim: SKIP LOCKED means two schedulers never take the same source. The 10-minute
    # lease also recovers sources whose worker crashed: they simply become due again.
    with engine.begin() as c:
        ids = c.execute(text("""UPDATE sources SET next_fetch_at = now() + interval '10 minutes'
            WHERE id IN (SELECT id FROM sources WHERE active AND next_fetch_at <= now()
                         ORDER BY priority, next_fetch_at FOR UPDATE SKIP LOCKED LIMIT 50) RETURNING id""")).scalars().all()
    for i in ids: collect.delay(str(i))
    return len(ids)

def save(src, e):
    url, title = e.get("link"), clean(e.get("title"), 220)
    if not url or not title: return 0
    desc, th = clean(e.get("summary")), hashlib.sha1(re.sub(r"\W+", " ", title.lower()).strip().encode()).hexdigest()
    with engine.begin() as c:
        if c.execute(text("SELECT 1 FROM articles WHERE title_hash=:h"), {"h": th}).first(): return 0   # syndicated copy
        aid = c.execute(text("""INSERT INTO articles(canonical_url,original_url,title,description,publisher,category,topic,title_hash,published_at)
            VALUES(:cu,:u,:t,:d,:p,:cat,:tp,:th,:pa) ON CONFLICT (canonical_url) DO NOTHING RETURNING id"""),
            {"cu": canon(url), "u": url, "t": title, "d": desc, "p": src["name"], "cat": src["category"],
             "tp": classify(title, desc), "th": th, "pa": published(e)}).scalar()
        if aid is None: return 0
        c.execute(text("INSERT INTO article_sources(article_id,source_id) VALUES(:a,:s)"), {"a": aid, "s": src["id"]})
        names = author_names(e); low = {n.lower() for n in names}; body = f"{title} {desc}"
        for n in names:
            c.execute(text("INSERT INTO article_authors VALUES(:a,:n) ON CONFLICT DO NOTHING"), {"a": aid, "n": n})
        for slug, name, rx in PEOPLE_M:
            ev = "author" if name.lower() in low else ("mentioned" if rx.search(body) else None)
            if ev: c.execute(text("INSERT INTO article_people VALUES(:a,:p,:e) ON CONFLICT DO NOTHING"), {"a": aid, "p": slug, "e": ev})
        for slug, rx in ORG_M:
            if rx.search(body): c.execute(text("INSERT INTO article_orgs(article_id,org_slug) VALUES(:a,:o) ON CONFLICT DO NOTHING"), {"a": aid, "o": slug})
    return 1

@app.task(name="tasks.collect")
def collect(source_id):
    t0, started = time.time(), datetime.now(timezone.utc)
    with engine.begin() as c:
        s = c.execute(text("SELECT * FROM sources WHERE id=:i"), {"i": source_id}).mappings().first()
    if not s: return
    found = new = 0; err = code = etag = lm = None
    try:
        h = {"User-Agent": UA}
        if s["etag"]: h["If-None-Match"] = s["etag"]
        if s["last_modified"]: h["If-Modified-Since"] = s["last_modified"]
        r = requests.get(s["url"], headers=h, timeout=20); code = r.status_code
        if code != 304:
            r.raise_for_status()
            feed = feedparser.parse(r.content[:5_000_000])          # cap response size
            if feed.bozo and not feed.entries: raise ValueError("unparseable feed")
            found = len(feed.entries); new = sum(save(s, e) for e in feed.entries)
            etag, lm = r.headers.get("ETag"), r.headers.get("Last-Modified")
    except Exception as ex:
        err = str(ex)[:300]; log.warning("%s failed: %s", s["name"], err)
    ok = err is None; fails = 0 if ok else s["failure_count"] + 1
    delay = s["polling_interval_minutes"] * (1 if ok else 2 ** min(fails, 4))      # exponential backoff
    with engine.begin() as c:
        c.execute(text("""UPDATE sources SET last_checked_at=now(), last_success_at=CASE WHEN :ok THEN now() ELSE last_success_at END,
            failure_count=:f, last_error=:e, health_status=:h, etag=COALESCE(:et,etag), last_modified=COALESCE(:lm,last_modified),
            next_fetch_at=now() + make_interval(mins => :d) WHERE id=:i"""),
            {"ok": ok, "f": fails, "e": err, "h": "healthy" if ok else "degraded", "et": etag, "lm": lm, "d": delay, "i": source_id})
        c.execute(text("""INSERT INTO source_runs(source_id,started_at,finished_at,status,items_found,items_new,response_status,duration_ms,error_message)
            VALUES(:i,:s,now(),:st,:f,:n,:c,:ms,:e)"""),
            {"i": source_id, "s": started, "st": "ok" if ok else "error", "f": found, "n": new, "c": code, "ms": int((time.time() - t0) * 1000), "e": err})
    return new
