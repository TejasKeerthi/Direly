# Direly — Agent Regression Studio

Direly is a full-stack evaluation workspace for understanding why an AI agent's behavior changed between releases. It turns versioned evaluation records into paired comparisons, evidence-linked failure groups, trace inspections and patch-verification reports.

The repository's original frontend prototype has been extended with a working REST service, persistent storage, a responsive dashboard and a real HTTP-agent runner.

## What you can do

- Import up to 500 test cases per run (2 MB per request) with input, expected and actual output, measured latency, optional failure metadata, chronological trace events and a versioned component manifest.
- Compare two immutable runs of the same project and suite. Cases must have the same ID, input, expected output and matcher to be comparable.
- Separate **new regressions**, **persistent failures**, **improvements** and **stable passes**. View matched pass rates, percentage-point change, P50 latency and excluded fixtures.
- Group failure fingerprints by category and component; inspect both versions' recorded traces and component diffs. Evidence coverage ranks directly implicated changed components, not invented causal probabilities.
- Execute targeted or full replay of the included corrected sample agent, or verify a separately executed and imported patch for your own agent. Track missing cases, recovered regressions and collateral failures.
- Export comparison reports, raw runs and verification reports as JSON.
- Use persistent local SQLite without any external account, or MongoDB (including Atlas) for persistent document storage.

## Quick start (Python 3.12+, Node.js 22+)

```bash
git clone https://github.com/TejasKeerthi/Direly.git
cd Direly
python -m venv .venv
source .venv/bin/activate  # Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -r backend/requirements.txt
cd frontend
npm ci
npm run build
cd ..
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). The interactive API specification is at [/docs](http://127.0.0.1:8000/docs). No API key, LLM subscription or MongoDB account is needed for the local installation. SQLite saves runs in `data/direly.sqlite3`.

For frontend development, run the backend as above and use `cd frontend && npm run dev` in another terminal. Vite proxies API requests to port 8000. Set `VITE_API_BASE_URL` only if the API runs on another origin and configure the backend's CORS allowlist.

### Run with MongoDB locally

```bash
docker compose up --build
```

Open http://127.0.0.1:8000. Compose runs MongoDB on its private network and keeps database contents in the `mongo_data` volume. The app is bound to localhost, not publicly exposed.

## Reproducible sample

The built-in order-support agent executes a deterministic 60-case suite on startup. The original 54/60 pass baseline falls to 36/60 after a tool parameter changes from `order_id` to `id` without updating the prompt. Eighteen new schema failures are distinct from six pre-existing archive/CRM failures. The corrected fixture version fixes the parameter mismatch.

Targeted replay tests 18 newly regressed cases; full replay evaluates all 60 matched cases, including the original six failures. The sample uses modeled latency values and does not call a live model or external order system. All outcomes and traces are calculated by executing the sample implementation.

## Evaluate your own agent

The CLI calls an HTTP agent **from your computer or CI runner**, measures elapsed time, evaluates exact or substring assertions, and writes importable JSON. No arbitrary remote agent URLs are executed by the Direly API.

Start the bundled example agent in a second terminal:

```bash
python -m uvicorn examples.agent:app --host 127.0.0.1 --port 8001
```

Run three versions against the same suite, saving results locally and uploading them:

```bash
python -m backend.runner --suite examples/suite.json --agent-url http://127.0.0.1:8001/evaluate --project-id example-orders --project-name "External Order Agent" --version v1 --manifest examples/manifest-v1.json --output reports/v1.json --direly-url http://127.0.0.1:8000
python -m backend.runner --suite examples/suite.json --agent-url http://127.0.0.1:8001/evaluate --project-id example-orders --project-name "External Order Agent" --version v2 --manifest examples/manifest-v2.json --output reports/v2.json --direly-url http://127.0.0.1:8000
python -m backend.runner --suite examples/suite.json --agent-url http://127.0.0.1:8001/evaluate --project-id example-orders --project-name "External Order Agent" --version v3 --manifest examples/manifest-v3.json --output reports/v3.json --direly-url http://127.0.0.1:8000
```

Select **External Order Agent**, compare v1 and v2, and select v3 in Fix verification. Expect 3/4 → 1/4 → 3/4 passes with two recovered regressions. The example code intentionally leaves one unsupported request failing.

To connect your actual agent, replace the URL, suite and manifests. Your endpoint receives `{"case_id":"order-1","input":"order 123","version":"v1"}` and returns:

```json
{
  "output": "Order 123 found",
  "events": [
    {"timestamp_ms": 10, "type": "tool_call", "component": "order_tool", "message": "Lookup order", "status": "success"}
  ]
}
```

On a terminal agent failure, optionally return `error` with `category`, `component`, and `message`. For non-string output, the runner serializes JSON with sorted keys before comparison. To use a different agent protocol, adapt the request/response in `backend/runner.py`, or export the evaluation results from your existing framework. A valid run schema is available in Swagger UI. You can omit `--direly-url` and import files later using the dashboard. Set `DIRELY_AGENT_TOKEN` for bearer authentication to your selected agent endpoint; `DIRELY_API_KEY` is a separate key for Direly ingestion.

## Deploy one service

The Dockerfile builds the frontend and packages it with FastAPI. A Render Blueprint (`render.yaml`) configures a free-plan public demo at deployment. Connect your GitHub repository to a Render Blueprint, fill in `MONGODB_URI` with an Atlas database connection string (or leave it empty for SQLite), then deploy. Your hosting provider's plan eligibility and limits may change; free instances may sleep, and their local filesystem may be ephemeral. Use MongoDB for durable hosted run data.

Store all secrets in your hosting dashboard, never in GitHub. Configure MongoDB network access and a database user with appropriate access. The Blueprint generates a workspace API key; copy it privately to the dashboard's System & access panel, or set it in your CLI environment. Public visitors see only the executable sample and can run non-persisted fixture replays. Imported runs and persisted private operations require the key.

| Variable | Purpose |
| --- | --- |
| `MONGODB_URI` | Optional MongoDB connection string; otherwise SQLite |
| `DB_NAME` | MongoDB database name, default `direly` |
| `DIRELY_DB_PATH` | SQLite DB file, default `data/direly.sqlite3` |
| `DIRELY_PUBLIC_DEMO` | Set `true` for hosting; unauthenticated access to sample only |
| `DIRELY_API_KEY` | Random shared workspace access key; required for private imports on hosted demo |
| `DIRELY_CORS_ORIGINS` | Comma-separated frontend origins; default local Vite origins |
| `PORT` | Container listening port, default 8000 |

Local mode without a key is intentionally writable; do not expose that mode on the internet. This is a single-workspace application with a shared key, not a multi-tenant user management system. Sanitize private data before ingestion. Common credential fields are redacted on a best-effort basis, not a guarantee of removing all secrets.

## Architecture

```mermaid
flowchart LR
    A[Agent or evaluation pipeline] --> B[HTTP runner / JSON import]
    B --> C[FastAPI ingestion]
    C --> D[(MongoDB or SQLite)]
    D --> E[Paired-case analytics]
    E --> F[React dashboard]
    D --> G[Patch verification]
    G --> F
```

API: `GET /api/health`, `GET /api/projects`, `GET /api/projects/{id}/runs`, `POST /api/runs`, `GET /api/runs/{id}`, `GET /api/runs/{id}/cases/{case_id}`, `GET /api/compare?baseline=ID&candidate=ID`, `GET /api/findings`, `POST /api/replay`, `GET /api/projects/{id}/replays`.

Imported agent outcomes are supplied by an evaluation pipeline or the included runner; Direly does not fabricate new traces or automatically prove causation. A targeted replay cannot establish absence of collateral failures outside its scope. Full replay checks the comparable suite only.

## Tests

```bash
python -m pip install -r backend/requirements-test.txt
python -m pytest -q
cd frontend && npm ci && npm run build
```

Tests cover the deterministic sample, paired cohorts, exclusion rules, replay scope and missing fixtures, trace redaction, persistent SQLite, private workspace access, MongoDB adapter with mongomock, and external runner behavior. The CI workflow runs backend tests and the frontend production build. A live Atlas deployment requires your own database credentials.
