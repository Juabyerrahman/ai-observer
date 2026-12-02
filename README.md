# AI Observer

An open, real-time AI intelligence observatory covering model releases, arXiv research preprints, influential researchers, leading AI organizations, and engineering blogs across **Today only**, **Yesterday**, **Past 7 days**, **Past 30 days**, and **Past news** windows.

## Run Locally (Zero Dependencies)

```bash
python3 collector.py
python3 local_server.py --port 8000
```

Open `http://127.0.0.1:8000`.

## Deploy Publicly (Render / Railway / Docker)

The `Dockerfile` binds `0.0.0.0:$PORT` immediately, seeds from `static/feed.json` on first boot, runs an initial live scrape in the background, and refreshes all 21 feeds every 60 minutes (`AUTO_SCRAPE=1`).

- **Render:** Create a new Web Service or Blueprint from this repository (`render.yaml` is preconfigured).
- **Railway:** Create a new Project -> Deploy from GitHub repo (`railway.toml` + `Dockerfile` are preconfigured).

## Full PostgreSQL + Celery Stack

```bash
ADMIN_TOKEN=pick-a-secret docker compose up --build
```
