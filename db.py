import os, sqlite3

DB = os.environ.get("AIO_DB", os.path.join(os.path.dirname(os.path.abspath(__file__)), "observer.db"))
SCHEMA = """
CREATE TABLE IF NOT EXISTS sources(name TEXT PRIMARY KEY, url TEXT, category TEXT, etag TEXT,
  last_modified TEXT, last_checked_at TEXT, last_success_at TEXT, failure_count INTEGER DEFAULT 0, last_error TEXT);
CREATE TABLE IF NOT EXISTS source_runs(id INTEGER PRIMARY KEY AUTOINCREMENT, source_name TEXT,
  started_at TEXT, finished_at TEXT, status TEXT, items_found INTEGER DEFAULT 0, items_new INTEGER DEFAULT 0,
  response_status INTEGER, duration_ms INTEGER, error_message TEXT);
CREATE TABLE IF NOT EXISTS articles(id INTEGER PRIMARY KEY, canonical_url TEXT UNIQUE, original_url TEXT,
  title TEXT, description TEXT, publisher TEXT, category TEXT, published_at TEXT, discovered_at TEXT,
  topic TEXT, title_hash TEXT);
CREATE INDEX IF NOT EXISTS idx_pub ON articles(published_at);
CREATE INDEX IF NOT EXISTS idx_disc ON articles(discovered_at);
CREATE INDEX IF NOT EXISTS idx_hash ON articles(title_hash);
CREATE TABLE IF NOT EXISTS article_authors(article_id INTEGER, name TEXT, UNIQUE(article_id, name));
CREATE TABLE IF NOT EXISTS people(slug TEXT PRIMARY KEY, name TEXT, known_for TEXT);
CREATE TABLE IF NOT EXISTS organizations(slug TEXT PRIMARY KEY, name TEXT, org_type TEXT);
CREATE TABLE IF NOT EXISTS article_people(article_id INTEGER, person_slug TEXT, evidence TEXT,
  UNIQUE(article_id, person_slug));
CREATE TABLE IF NOT EXISTS article_orgs(article_id INTEGER, org_slug TEXT, evidence TEXT DEFAULT 'mentioned',
  UNIQUE(article_id, org_slug));
"""

def connect():
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    c.executescript(SCHEMA)
    return c
