# Iran News · اخبار ایران

Iran News is a standalone Persian report reader. It serves the feed, saved reports, article links, and its collection API from a single process. It owns its own accounts and SQLite data.

## Run on Windows

Use Node.js 24+ and Python 3.13+. Run these commands from `irannews`.

```powershell
npm.cmd ci
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.lock
Copy-Item .env.example .env
```

Set `NEWSREADER_ADMIN_PASSWORD` in `.env` to create the initial administrator, or create the administrator interactively with `.\.venv\Scripts\python.exe api/manage.py add-user admin --admin`. An existing identity database takes precedence during startup. Other accounts can be added with the same command and their username.

```powershell
npm.cmd run build
.\.venv\Scripts\python.exe -m uvicorn --app-dir api newsreader.main:create_app --factory --env-file .env --host 127.0.0.1 --port 8011
```

Open [localhost:8011/newsreader](http://localhost:8011/newsreader). The API is under `/api/newsreader` and the health check is `/health`. To develop the frontend with hot reload, leave the API running and run `npm.cmd run dev` from a second terminal. Open [localhost:5174](http://localhost:5174).

Use `npm` and `.venv/bin/python` on Linux or macOS.

## Bring over existing reports and accounts

For a fresh start, use the setup above. To retain existing reading state, import before first startup, or select a new destination with `--data` and set `NEWSREADER_DATA` to that destination when starting the app.

```powershell
.\.venv\Scripts\python.exe api/manage.py import-onei ..\.onei.web\data
```

Pass the actual old data path or a consistent backup. Stop the old News Reader while taking the snapshot. The import copies the reports database and archive and preserves account IDs, bookmarks, and source selections. Active users with a News Reader grant and active oneI administrators keep their passwords and sign in again. The imported store is independent after the copy.

## Test and deploy separately

```powershell
npm.cmd run build
.\.venv\Scripts\python.exe -B -m pytest -q api/tests
```

Create an empty HamGit project and point this repository at its clone URL.

```powershell
git remote add origin 'https://hamgit.ir/your-group/irannews.git'
git push -u origin main
```

The included pipeline installs the locked dependencies, builds the web app, and runs only the Iran News API tests. The web job publishes `web/dist` as an artifact. Enable a runner that can pull the Node and Python images and reach the package registries.

For deployment, run the build and serve it with the Uvicorn command above. Set `NEWSREADER_DATA` to a persistent directory and use one application worker so there is one collector. Put the app on its own HTTPS hostname, preserve the public host and scheme at the reverse proxy, and set `NEWSREADER_SECURE_COOKIE=1`. Back up the full data directory to retain the identity database, reports, archive, bookmarks and preferences.

Use `NEWSREADER_OFFLINE=1` to browse an existing archive without fetching. The source registry is `api/newsreader/config/news.yaml`. Optional settings include `NEWSREADER_SOURCES_FILE`, `NEWSREADER_SCHEDULE_ENABLED`, `NEWSREADER_REFRESH_SECONDS`, `NEWSREADER_WORKERS`, `NEWSREADER_ENRICHMENT_WORKERS`, `NEWSREADER_HTTP_TIMEOUT`, `NEWSREADER_COLLECTION_HOURS`, `NEWSREADER_MAX_REPORTS_PER_SOURCE`, and `NEWSREADER_ARCHIVE_MAX_BYTES`.

The reader and its assets were extracted from oneI's `news/` module. Vazirmatn's font license is bundled with the font.

## Production (ecolab)

CI (`.gitlab-ci.yml`, the shared ecolab/ci-templates) runs the web build and
the API tests on the public server's runner, then builds the root
`Dockerfile` into `registry.irananalytics.ir/public/irannews`. The image holds
the API and the built web app, runs one Uvicorn worker as UID 1000 on port
8011 and keeps its data in `/data`. The pipeline's manual **deploy** job on
`main` releases it to `https://gerandoronline.ir` (infra role `exit_apps`),
which sets `NEWSREADER_ADMIN_USER`, `NEWSREADER_ADMIN_PASSWORD` and
`NEWSREADER_SECURE_COOKIE=1` and keeps `/data` on the server.

