CREATE TABLE IF NOT EXISTS sources(
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(), name TEXT UNIQUE NOT NULL, url TEXT NOT NULL,
  source_type TEXT DEFAULT 'rss', category TEXT, active BOOLEAN DEFAULT TRUE,
  polling_interval_minutes INT DEFAULT 60, priority INT DEFAULT 5, config JSONB DEFAULT '{}'::jsonb,
  etag TEXT, last_modified TEXT, last_checked_at TIMESTAMPTZ, last_success_at TIMESTAMPTZ,
  next_fetch_at TIMESTAMPTZ DEFAULT now(), failure_count INT DEFAULT 0, last_error TEXT,
  health_status TEXT DEFAULT 'healthy');
CREATE TABLE IF NOT EXISTS source_runs(
  id BIGSERIAL PRIMARY KEY, source_id UUID REFERENCES sources(id) ON DELETE CASCADE,
  started_at TIMESTAMPTZ, finished_at TIMESTAMPTZ, status TEXT, items_found INT, items_new INT,
  response_status INT, duration_ms INT, error_message TEXT);
CREATE TABLE IF NOT EXISTS articles(
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(), canonical_url TEXT UNIQUE NOT NULL, original_url TEXT NOT NULL,
  title TEXT NOT NULL, description TEXT, publisher TEXT, category TEXT, topic TEXT, title_hash TEXT,
  published_at TIMESTAMPTZ, discovered_at TIMESTAMPTZ DEFAULT now(), processed_at TIMESTAMPTZ,
  processing_status TEXT DEFAULT 'pending', raw_metadata JSONB,
  search tsvector GENERATED ALWAYS AS (to_tsvector('english', coalesce(title,'') || ' ' || coalesce(description,''))) STORED);
CREATE INDEX IF NOT EXISTS ix_art_pub ON articles(published_at DESC);
CREATE INDEX IF NOT EXISTS ix_art_hash ON articles(title_hash);
CREATE INDEX IF NOT EXISTS ix_art_search ON articles USING GIN(search);
CREATE TABLE IF NOT EXISTS article_sources(article_id UUID REFERENCES articles(id) ON DELETE CASCADE,
  source_id UUID REFERENCES sources(id) ON DELETE CASCADE, discovered_at TIMESTAMPTZ DEFAULT now(),
  PRIMARY KEY(article_id, source_id));
CREATE TABLE IF NOT EXISTS article_authors(article_id UUID REFERENCES articles(id) ON DELETE CASCADE,
  name TEXT, PRIMARY KEY(article_id, name));
CREATE INDEX IF NOT EXISTS ix_aa_name ON article_authors(name);
CREATE TABLE IF NOT EXISTS people(slug TEXT PRIMARY KEY, name TEXT NOT NULL, known_for TEXT,
  verification_status TEXT DEFAULT 'curated');
CREATE TABLE IF NOT EXISTS organizations(slug TEXT PRIMARY KEY, name TEXT NOT NULL, org_type TEXT, website_url TEXT);
CREATE TABLE IF NOT EXISTS article_people(article_id UUID REFERENCES articles(id) ON DELETE CASCADE,
  person_slug TEXT REFERENCES people(slug), evidence TEXT NOT NULL, PRIMARY KEY(article_id, person_slug));
CREATE TABLE IF NOT EXISTS article_orgs(article_id UUID REFERENCES articles(id) ON DELETE CASCADE,
  org_slug TEXT REFERENCES organizations(slug), evidence TEXT NOT NULL DEFAULT 'mentioned', PRIMARY KEY(article_id, org_slug));
