import os, re
from sqlalchemy import create_engine, text
from config import ORGS, PEOPLE, SOURCES

engine = create_engine(os.environ.get("DATABASE_URL", "postgresql+psycopg2://aio:aio@localhost:5432/aio"), pool_pre_ping=True)
PEOPLE_M = [(p["slug"], p["name"], re.compile(r"\b" + re.escape(p["name"]) + r"\b", re.I)) for p in PEOPLE]
ORG_M = [(o["slug"], re.compile(r"\b(" + "|".join(map(re.escape, o["match"])) + r")\b", re.I)) for o in ORGS]

def init():
    """Create tables and seed. Safe to run from several containers at once."""
    schema = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "schema.sql")).read()
    with engine.begin() as c:
        c.exec_driver_sql("SELECT pg_advisory_xact_lock(42)")
        c.exec_driver_sql(schema)
        for s in SOURCES:   # admin edits survive restarts: existing names are never overwritten
            c.execute(text("INSERT INTO sources(name,url,category) VALUES(:name,:url,:category) ON CONFLICT (name) DO NOTHING"), s)
        for p in PEOPLE:
            c.execute(text("INSERT INTO people(slug,name,known_for) VALUES(:slug,:name,:known_for) "
                           "ON CONFLICT (slug) DO UPDATE SET name=EXCLUDED.name, known_for=EXCLUDED.known_for"), p)
        for o in ORGS:
            c.execute(text("INSERT INTO organizations(slug,name,org_type) VALUES(:s,:n,:t) "
                           "ON CONFLICT (slug) DO UPDATE SET name=EXCLUDED.name"), {"s": o["slug"], "n": o["name"], "t": o["org_type"]})
