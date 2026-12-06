# ImpactIQ — AI-Powered Code Change Impact Analysis & Risk Prediction System

ImpactIQ is a full-stack software engineering intelligence platform that ingests real software repositories (via GitHub URL or ZIP archive), parses ASTs and syntax trees, builds interactive dependency graphs, detects code changes across versions/commits/PRs/diffs, predicts direct and indirect downstream/upstream impact, calculates explainable regression risk scores, recommends targeted tests, and generates evidence-grounded AI explanations and exportable reports.

---

## Core Capabilities

- **Dual Ingestion System**:
  - **GitHub Integration**: SSRF-hardened HTTPS GitHub URL validation, branch/commit/PR inspection, public & encrypted-token private repository ingestion, rate-limit handling.
  - **Secure ZIP Upload**: Drag-and-drop upload with Zip Slip, path traversal, symlink rejection, ZIP bomb protection, configurable ignored directories, and automatic project root detection.
- **Project Scanner & Multi-Language Parsing**:
  - Full AST/Tree-sitter symbol, import, call, inheritance, API endpoint, DB model, and test discovery for **Python**, **JavaScript**, **TypeScript/TSX**, and **Java**.
  - Honest `partial` / `metadata_only` classification for configuration/other languages without fabricating unsupported edges.
- **NetworkX Dependency Graph Engine & React Flow Explorer**:
  - Typed nodes (`file`, `class`, `function`, `method`, `api_endpoint`, `db_model`, `test_case`) and typed edges (`IMPORTS`, `CALLS`, `INHERITS`, `IMPLEMENTS`, `USES`, `EXPOSES_API`, `ACCESSES_MODEL`, `TESTS`).
  - BFS/DFS traversal, direct & transitive dependencies, reverse dependents, shortest path, degree/betweenness centrality, and connected components.
- **Change Detection & Impact Prediction**:
  - Compare ZIP snapshots, GitHub branches/commits/PRs, manual file selections, or unified patches.
  - Directional traversal preserving upstream callers vs. downstream callees, distance, evidence, and non-deterministic impact phrasing (*Potentially affected*, *Requires validation*).
- **Explainable Deterministic Risk Engine**:
  - Transparent 0–100 weighted scoring across 5 orthogonal factors (Dependency Blast Radius, Component Criticality, Change Complexity, Test Mapping Deficit, Historical Frequency), distinguishing measured facts from heuristics.
  - Includes an ML extension interface (`RiskPredictorInterface`) kept inactive until labeled training data exists.
- **Test Intelligence & Isolated Execution**:
  - Discovers Pytest, unittest, Jest, Vitest, and JUnit tests; maps tests to impacted code (`confirmed` vs `inferred`); flags coverage gaps; generates labeled test scenario suggestions.
  - Optional Docker-isolated execution (`--network=none`, `--read-only`, CPU/RAM/PID caps); disabled by default (`ALLOW_SANDBOX_TEST_EXECUTION=false`).
- **Evidence-Grounded AI Assistant**:
  - Configurable LLM providers (`openai`, `gemini`, `anthropic`, or `disabled` deterministic evidence summary).
  - Prompt-injection defenses treating repository content strictly as untrusted data.
- **Reports & History**:
  - Exportable **PDF**, **JSON**, and **CSV** engineering reports and historical change risk comparison.

---

## System Architecture

```text
Frontend (React + TS + Vite + Tailwind + React Flow + Recharts)
   │  REST + SSE (/api/v1)
   ▼
Backend (FastAPI + Pydantic v2 + SQLAlchemy 2.0 + Alembic)
   ├── Auth & Security (JWT, bcrypt, Fernet token encryption, SSRF/ZIP guards, rate limiting)
   ├── Ingestion (GitHub REST API, Secure ZIP Extractor)
   ├── Code Intelligence (Scanner, Python AST, Tree-sitter JS/TS/Java)
   ├── Dependency Graph (NetworkX DiGraph + centrality + path queries)
   ├── Impact & Risk Engines (Directional BFS, Deterministic Baseline v1)
   ├── Test Intelligence & AI Assistant (Provider abstraction + evidence builder)
   └── Background Workers (Celery + Redis, or local ThreadPoolExecutor)
   │
   ▼
Database (PostgreSQL 16 with JSONB / SQLite dev fallback) + Shared Storage
```

---

## Project Structure

```text
impactiq/
├── backend/
│   ├── app/
│   │   ├── api/v1/          # FastAPI routers (auth, projects, repositories, uploads, analysis, changes, testing, ai, reports)
│   │   ├── ai/              # Provider abstraction & prompt-injection-hardened evidence builder
│   │   ├── analyzers/       # Project scanner, language & framework detection
│   │   ├── core/            # Settings, DB engine, security, rate limiter
│   │   ├── graph/           # NetworkX dependency builder & graph algorithms
│   │   ├── impact/          # Change detector & directional impact predictor
│   │   ├── models/          # 23 normalized SQLAlchemy ORM entities
│   │   ├── parsers/         # Python AST + Tree-sitter (Python, JS/TS, Java)
│   │   ├── risk/            # Deterministic risk scoring & ML extension point
│   │   ├── schemas/         # Pydantic v2 request/response contracts
│   │   ├── services/        # GitHub, ZIP, 8-stage pipeline, PDF/CSV/JSON reports, audit logs
│   │   ├── testing/         # Test discovery, mapping, ranking, optional Docker sandbox
│   │   ├── utils/           # Hashing, path safety, workspace retention cleanup
│   │   └── workers/         # Celery app, tasks, and local fallback dispatcher
│   ├── migrations/          # Alembic configuration and schema migrations
│   ├── tests/               # Unit tests, end-to-end sample repo integration tests, evaluation benchmark
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── components/      # UI primitives, layout guards, side-by-side DiffViewer
│   │   ├── layouts/         # AppLayout (dark navy primary + light toggle)
│   │   ├── pages/           # Dashboard, NewAnalysis, ProjectOverview, DependencyExplorer, ChangeImpact, AiInsights, HistoryReports, Auth, Settings
│   │   ├── services/        # Typed API client + XHR upload progress + SSE stream URL
│   │   ├── stores/          # Zustand auth & theme store
│   │   └── types/           # Strict TypeScript interfaces
│   └── package.json
├── storage/                 # Isolated snapshot workspaces (gitignored)
├── docs/                    # Technical implementation plan
├── docker-compose.yml       # PostgreSQL, Redis, FastAPI, Celery worker, Nginx frontend
└── .env.example
```

---

## Quick Start (Local Development)

### 1. Environment Configuration
```bash
cp .env.example .env
```
Edit `.env` to set `SECRET_KEY`, `DATABASE_URL` (PostgreSQL or `sqlite:///./impactiq_dev.db` for zero-dependency local dev), and optional `AI_PROVIDER` / `AI_API_KEY`.

### 2. Backend Setup & Database Migrations
```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate  |  Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload --port 8000
```
OpenAPI docs are available at `http://localhost:8000/docs`.

### 3. Background Worker (Optional Celery + Redis)
By default `TASK_RUNNER=local` runs background jobs in an async thread pool. For distributed execution with Redis:
```bash
# Set TASK_RUNNER=celery, CELERY_BROKER_URL, CELERY_RESULT_BACKEND in .env
celery -A app.workers.celery_app worker --loglevel=info
```

### 4. Frontend Setup
```bash
cd frontend
npm install
npm run dev
```
Open `http://localhost:5173`.

---

## GitHub Integration & AI Provider Setup

- **Private GitHub Repositories**: Users can store a fine-grained Personal Access Token in **Profile & Settings** (encrypted at rest using Fernet) or supply one per analysis request.
- **AI Explanations**: Set `AI_PROVIDER` to `openai`, `gemini`, or `anthropic` along with `AI_API_KEY` and `AI_MODEL` in `.env`. When `AI_PROVIDER=disabled`, ImpactIQ honestly marks external LLM synthesis unavailable and returns an evidence-grounded deterministic summary.

---

## Running Tests & Evaluation Benchmark

### Backend Unit & Integration Tests
```bash
cd backend
pytest -v
```

### Evaluation Benchmark (Sample Python & React/TS Repos)
```bash
cd backend
python -m tests.benchmark_evaluation
```

### Frontend Build & Tests
```bash
cd frontend
npm run build
npm test
```

---

## Docker Deployment

```bash
cp .env.example .env
# Set strong SECRET_KEY and POSTGRES_PASSWORD in .env
docker compose up --build -d
```
- Frontend: `http://localhost:5173`
- Backend API: `http://localhost:8000`
- PostgreSQL: `localhost:5432`
- Redis: `localhost:6379`
