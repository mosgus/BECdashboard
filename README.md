# Blue Eagle Capital — Portfolio Dashboard

A portfolio analysis and research tool for Blue Eagle Capital. It combines a shared universe of
securities, per-browser portfolios with optimization, forward models, risk and research tools, and a
Macro page with country, sector and theme scorecards that are updated weekly from uploaded data.

| | |
|---|---|
| **Live app** | https://blueeaglecapital.onrender.com |
| **Backend API** | https://blue-eagle-backend.onrender.com (interactive docs at `/docs`) |
| **Hosting/Dashboard** | https://dashboard.render.com (backend, frontend and Postgres, in one account via GitHub) |
| **Repository** | https://github.com/mosgus/BECdashboard (branch `main`) |

The code is a ground-up rewrite of an earlier prototype. The prototype is kept, frozen and
unmaintained, on the `old_prototype` branch. `REBUILD.md` is the decision log: the reasoning behind
every design choice in this README, including the choices that were reversed.

---

## What the app does

Top navigation: **Universe · Portfolios · Macro · Settings & Ops**.

| Page | What it does |
|---|---|
| `/` (home) | An AI market briefing (Gemini, summarising stored headlines) and a news feed |
| `/universe` | The shared list of tickers: add, refresh and delete; filters; charts; live quotes and day change; CSV and zip export |
| `/ticker/:symbol` | One ticker: a price chart with technical indicators and signal states, plus a risk profile (rolling volatility and related measures) |
| `/portfolios` | Portfolios stored in the browser, by weight or by **shares** (shares × last close plus cash in dollars). Create from scratch or from an admin preset; CSV import and export, including brokerage-style `ticker,shares` files |
| Portfolio → **Holdings** | Positions with a cash row, average cost per share and realized gains, and value/return charts |
| Portfolio → **Historical Optimize** | Eight optimizer modes; current vs optimized metrics and chart vs SPY; a "Cash to deploy" slider; a trade table in shares and dollars; CSV export; Apply to portfolio |
| Portfolio → **Forward Models** | **CAPM Allocation** (conviction views, target vs current, sized trades with dollar VaR, Capital Allocation Line); **Monte Carlo**; **Forecast**. Each has a built-in guide |
| Portfolio → **Risk & Performance** | **Health** (volatility, beta, risk share per holding, effective holdings); **Performance** vs SPY (CAGR, Sharpe and its 95% range, drawdown, alpha); **Scenarios** (stress tests); **Attribution** (Fama-French 3-factor) |
| Portfolio → **Research** | **Overview**: a 0–100 Research Score with an explained breakdown and a one-click **PDF report**. **Compare Optimizers**: each optimizer scored on yearly out-of-sample holdouts. **Decision Memo**: a dated, saved investment memo |
| `/macro` → **Markets** | Developed and Emerging market scorecards (equity and economic), rebuilt from weekly FactSet, Bloomberg and S&P Global uploads plus downloaded constituent prices |
| `/macro` → **Sectors & Themes** | The Bloomberg Intelligence sector and theme rotation scorecards (momentum, revision breadth, earnings trend, relative value) with charts, rebuilt from a weekly Bloomberg pull |
| `/ops` (Settings & Ops) | System health, the job-run history, a **Force update** of the universe, the theme selector (light/dark), and an **Admin** section for managing portfolio presets |

Every page has a scrolling ticker strip, a backend status indicator, and light/dark themes.

**Shares-based portfolios.** When a portfolio has cash in dollars and a share count for every
position, shares are the source of truth. Weights are re-marked from shares × last close on every
price load, and every edit (Add, Sell, Apply) is a trade at the last close. Only the Holdings tab's
Price and Day % columns show the live intraday quote, and only for display.

---

## Routine operations (who does what, and when)

Everything below is done in the web app. None of it needs a developer.

### Macro → Markets: weekly
Open **Macro → Data**. Under **Markets**, upload the three files from the scorecard folder's
`1_terminal`:
- the **FactSet CY pull** (at a FactSet terminal);
- the **Bloomberg macro series**;
- the **S&P Global PMIs** values copy.

**How to get it** in the dialog lists the exact steps for each file. Each upload is signed with your
name.
- **Correction window:** for 1 hour after the first upload you can re-upload freely. After that the
  slot locks for 12 hours. **Revert** (back to the previous version) is always allowed.
- After a FactSet upload, the server downloads constituent prices from Yahoo (about 8 minutes) and
  then rebuilds the scorecard (about 2 minutes). The header shows a spinner while this runs, and the
  page reloads itself when it finishes.
- A warning appears on the page when any input is out of date.

### Macro → Sectors & Themes: weekly
At a Bloomberg terminal, refresh the workbook. **Refresh workbook** in the dialog downloads a copy,
and **How to get it** lists the steps. Save a **values copy** named
`Sector_Theme_Update_<yyyy-mm-dd>_values.xlsx`, then upload it under **Macro → Data → Sectors &
Themes**.
- The same 1-hour / 12-hour rule applies. **Delete newest pull** is always allowed and is signed.
- The page rebuilds itself in a few minutes (about 2–3 on Render).
- A warning appears if the newest pull is more than 14 days old.
- Each pull looks back 120 days, so weekly uploads leave no gaps. After a longer break, the upload is
  refused and the message says which look-back to set.

### Universe: automatic
Prices refresh automatically the first time someone visits after 09:30, 12:00 and 16:00 ET. There is
no scheduler, because the free Render backend sleeps when idle, so a visit is the trigger. **Settings
& Ops → Force update** runs a refresh immediately.

---

## Architecture

**Backend: Python 3.13, FastAPI, Postgres (on Render).**
- Code is layered by domain concept, not by page: config and pure helpers, then the database and
  cache, then the Yahoo boundary, then features. `routers/` are the only modules that know about HTTP.
  `REBUILD.md` → "Module map" has the full tier list.
- 17 tables (`backend/app/models.py`). The main groups:
  - price bars, quotes, fundamentals and the universe list;
  - news and the AI briefing;
  - job runs and app state;
  - portfolio presets;
  - Fama-French factors;
  - Macro uploads, price series and snapshots;
  - the Sectors & Themes archive, pulls, consolidated states and snapshots.
- **Heavy jobs** (the Macro price download and rebuild, and the Sectors & Themes update) run in child
  processes, one at a time, behind one app-wide lock. The backend has 512 MB of RAM, and the web
  process plus one job must fit in it.

**Frontend: Vite + React + TypeScript, Tailwind v4.**
- A static single-page app with a real router.
- One typed fetch client (`frontend/src/api/client.ts`) is the only network boundary.
- Charts use Recharts and are lazy-loaded. The PDF report uses jsPDF, which is also lazy-loaded and
  produces selectable, searchable text.

**Shared data lives on the server, personal data lives in the browser.**
- On the server: the universe, Macro data and presets are shared by everyone.
- In the browser: portfolios and decision memos live in `localStorage`, per browser. There are no user
  accounts, so this is the only way each person gets their own. CSV export is the backup and transfer
  path.

**Market data comes from Yahoo (yfinance).** Price history works from Render. The `quoteSummary`
endpoint, which needs a "crumb" token, does not, so fundamentals are best-effort and may be missing.
`REBUILD.md` → "Which Yahoo data needs the crumb" explains this. It is the most expensive thing in the
project to rediscover.

**Freshness is a rule, not a timer.** Stored prices are stale only if their newest bar predates the
last completed trading session, so repeated refreshes are cheap no-ops.

---

## Deployment (Render)

Three services in one Render account (https://dashboard.render.com). All of them deploy from the
**`main`** branch of the GitHub repo, automatically on every push.

| Service | Type | Settings |
|---|---|---|
| Backend (serves `blue-eagle-backend.onrender.com`) | Web Service | Root `backend`; build `pip install -r requirements.txt`; start `uvicorn app.main:app --host 0.0.0.0 --port $PORT`; Python from `backend/.python-version` |
| Frontend (serves `blueeaglecapital.onrender.com`) | Static Site | Root `frontend`; build `npm run build`; publish `dist`; **Rewrite rule `/*` → `/index.html`** (required, or reloading any page other than `/` returns 404) |
| Database | Postgres | Used by the backend through its **Internal** URL |

**Environment variables**
- Backend:
  - `DATABASE_URL` (Postgres Internal URL);
  - `CORS_ORIGINS` (the frontend's origin, no trailing slash);
  - `GEMINI_KEY` and optionally `GEMINI_MODEL`, for the home-page briefing.
- Frontend: `VITE_API_URL` (the backend's public URL). It is **baked in at build time**, so changing it
  needs a rebuild, not a restart.

**Things to know**
- **Database migrations are manual.** Render does not run them. From a machine whose `backend/.env`
  points at the production database: `cd backend && .venv/bin/alembic upgrade head`. Check with
  `alembic current` first.
- **A failed deploy keeps the old version live.** If a new feature doesn't appear, open the
  service's **Events / Logs** in Render before debugging code. You can also check that
  `https://blue-eagle-backend.onrender.com/openapi.json` lists the new routes.
  **Clear build cache & deploy** has fixed stuck deploys before.
- **Cold starts:** the backend sleeps after about 15 minutes idle, and its first request then takes
  about 40 seconds. The static site never sleeps.
- **Fresh setup order:** backend → frontend (its build bakes in the backend URL) → set the backend's
  `CORS_ORIGINS` to the frontend's origin and redeploy.

**One-time and developer-only commands** (run locally from `backend/`; they write to whichever
database `DATABASE_URL` names):
- `.venv/bin/python -m app.macro_price_download`: downloads Macro constituent prices by hand. Normally
  the server does this itself after each FactSet upload.
- `.venv/bin/python -m app.sector_archive_load "<2_data folder>" --by "<name>" --pulls "<saved pulls folder>"`:
  the one-time load of the Sectors & Themes history archive. It was **done on production on
  2026-12-03**, and only needs repeating for a brand-new database.

---

## Running locally

Two terminals, both from the repo root. The backend runs on `:8000`, the frontend on `:5173`.

**One-time setup**

```bash
brew install python@3.13
./backend/install.sh                     # creates backend/.venv and installs requirements-dev.txt
(cd frontend && npm install)
[ -f frontend/.env.local ] || echo 'VITE_API_URL=http://localhost:8000' > frontend/.env.local
```

`backend/.env` holds `DATABASE_URL` (Render's **External** URL; the Internal one only works inside
Render) and optionally `GEMINI_KEY` / `GEMINI_MODEL`.

> **Heads-up: `backend/.env` points at the production database.** A local backend reads and writes the
> same data the live app does. To run with no database at all, prefix the backend command with
> `DATABASE_URL=""`.

**Backend** (terminal 1)

```bash
cd backend && PATH="$PWD/.venv/bin:$PATH" uvicorn app.main:app --reload --port 8000
```

**Frontend** (terminal 2)

```bash
cd frontend && npm run dev
```

Open http://localhost:5173.

**Checks** (backend: about 1,340 tests; frontend: about 670)

```bash
(cd backend && DATABASE_URL="" .venv/bin/pytest -q)
(cd frontend && npx tsc -p tsconfig.app.json --noEmit && npm run test && npm run build)
```

Use exactly `tsc -p tsconfig.app.json`. A plain `tsc --noEmit` checks nothing in this project.

---

## Repository layout

| Path | What it is |
|---|---|
| `backend/app/` | The FastAPI app: `routers/` (HTTP), feature modules, `models.py` (tables), `config.py` |
| `backend/migrations/` | Alembic migrations (run manually; see Deployment) |
| `backend/hard_data/` | Bundled fallback snapshots for the Macro pages, the Sectors & Themes refresh workbook template, and their builder scripts |
| `backend/tests/` | Backend tests (pytest) |
| `frontend/src/` | The React app: `pages/`, `components/`, `lib/` (pure logic, unit-tested), `api/client.ts` |
| `REBUILD.md` | The decision log: why everything is the way it is. Read the relevant section before changing a feature |
| `contracts/` | Numbered work specifications (`contracts/done/` holds accepted ones, each with its audit) and planner tools (`contracts/tools/`) |
| `agent_prompts/` | The roles for the AI-assisted workflow (planner, implementer, executor); see `agent_prompts/README.md` |
| `reference files/` | Read-only snapshots of other software (e.g. the coworker's scorecard projects) that the Macro ports are checked against. Don't edit them |

---

## How work has been done

- **Branches:** `main` is the only active branch. `old_prototype` is the frozen earlier
  implementation. Read it in place with `git show old_prototype:path/to/file`, and never develop on it.
  Older notes in `REBUILD.md` and `contracts/` that say "`main`" for the old app mean `old_prototype`.
- **Contracts:** each change was written as a numbered contract (`contracts/NNNN-*.md`) with exact
  acceptance criteria, implemented, then audited against those criteria and archived to
  `contracts/done/` together with the audit. Contract numbers are cited throughout `REBUILD.md`.
- **Exact ports:** the Macro scorecards are ports of a coworker's Python projects. The tools in
  `contracts/tools/` (`macro_port_check.py`, `sector_port_check.py`, `sector_pipeline_check.py`,
  `sector_mem_check.py`) verify that the app's output matches the originals exactly and stays within
  the memory budget. Re-run them after changing any Macro model code.

---

## Known limitations

- **No user accounts, and writes are open.** Anyone who can reach the app can add tickers and upload
  Macro data. Uploads are signed with a typed name, not a login. The Admin passkey (in
  `frontend/src/lib/admin.ts`) only hides the presets editor. It is not security.
- **Portfolios live in one browser.** Clearing site data deletes them. Use CSV export to back up or to
  move between computers.
- **Performance treats cash as earning 0%,** while the Sharpe ratio subtracts the risk-free rate and
  Attribution credits cash with T-bill returns. Portfolios with a lot of cash look worse in
  Performance than they would if cash earned interest. Whether to change this is an open decision.
- **Sectors & Themes memory:** the weekly rebuild stays within the 512 MB backend until roughly 100
  weekly pulls (about 2028). After that, another memory trim is needed (see `REBUILD.md`).
- **Fama-French factor data arrives a month or two late,** so Attribution's window ends earlier than
  the other analyses.
- **Yahoo fundamentals are best-effort** (see Architecture), and the AI briefing inherits the news
  feed's loose relevance.

---

## Troubleshooting

- **The backend refuses to start with** `Environment variable X is set in your shell and differs from
  backend/.env`: a stale `export` is shadowing `.env`. Run `unset X` and retry.
- **`[Errno 48] Address already in use`:** a previous server is still running. Stop it with
  `kill -9 $(lsof -t -i :8000)`, or `:5173` for the frontend. `lsof -i :8000` shows what's using the
  port without killing it.
- **A page shows old data after an upload:** wait for the header spinner to finish. The page reloads
  itself, or reload the browser.
- **The live app works but a new feature is missing:** see "A failed deploy keeps the old version
  live" above.
- **Note:** the local git remote URL may still read `ngrom17/blue-eagle`. That's an older name for the
  same GitHub repo, and GitHub redirects it.
