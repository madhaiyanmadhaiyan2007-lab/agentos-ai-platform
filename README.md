# AgentOS — Autonomous Multi-Agent AI Digital Employee

**Architecture:** FastAPI · LangGraph · Google Gemini · Model Context Protocol (MCP) · React 18 + TypeScript · SQLite / Redis

AgentOS is a production-hardened autonomous multi-agent AI platform that transforms natural-language objectives and uploaded datasets into structured execution plans, coordinates five specialized LangGraph agents, executes allowlisted tools over official **MCP stdio**, enforces **Human-in-the-Loop (HITL)** approval checkpoints, streams real-time **Server-Sent Events (SSE)** telemetry, and exports verified **PDF** and **Excel (`.xlsx`)** deliverables.

---

## Key Features

- **5-Agent LangGraph Orchestration:** `Planner → Research → Analysis → Executor → Verifier` with conditional routing (skipping unused agents for simple tasks), bounded self-correction loops, and checkpointed verification resume on transient LLM errors.
- **Official Model Context Protocol (MCP) Integration:** Dedicated `agentos-mcp-server` over `stdio` transport with persistent managed `ClientSession` reuse, strict server/tool allowlists (`MCP_ALLOWED_SERVERS`), and transparent local fallback.
- **Deterministic Data Analytics & Verified Exports:**
  - **CSV Analysis:** Pandas & NumPy profiling, aggregations, correlations, trends, and outlier detection.
  - **Visualizations:** Automated Matplotlib PNG charts + interactive Recharts dashboards.
  - **Reports:** ReportLab PDFs (with atomic `KeepTogether` chart pagination and `Verified` stamps) and multi-sheet OpenPyXL `.xlsx` workbooks (live formulas, embedded charts, and formula-injection protection).
- **Human-in-the-Loop (HITL) Governance:** Database-persisted `ApprovalRequest` checkpoints pause workflows before sensitive deliverables, with atomic single-decision approval/rejection, `409 Conflict` replay protection, and immutable `AuditLog` trails.
- **JWT / OIDC Authentication & RBAC:** PBKDF2-SHA256 local accounts + OIDC RS256 JWKS verification, `HttpOnly` `SameSite=Lax` session cookies + Bearer JWTs, JTI logout revocation, `Admin` / `Operator` / `Viewer` RBAC, and tenant/ownership IDOR isolation.
- **Real-Time Observability & Premium Dark UI:** Live SSE (`/api/tasks/{id}/events`) with atomic sticky replay, interactive React Flow workflow graph, Three.js robot mascot, and route-split production bundle.

---

## System Architecture

```mermaid
flowchart TB
    Browser["React 18 + TypeScript SPA\n(Vite / React Flow / Recharts / Three.js)"]
    Proxy["Vite Dev Proxy or Nginx Reverse Proxy\n(TLS 1.2+ / Unbuffered SSE / Security Headers)"]
    Gateway["FastAPI Security Gateway\n(CORS / Rate Limiter / Size Bounds / JWT & OIDC RBAC)"]
    DB["SQLite WAL + Indexes\n(Users, Tasks, Approvals, Audits, Reports)"]
    Redis["Redis 7 (Optional)\n(Distributed Sliding-Window Rate Limiter)"]
    Bus["TaskEventBus (SSE)\n(Atomic Sticky Replay + Live Stream)"]
    Graph["LangGraph Orchestrator\n(LiveLangGraphExecutor / DemoTaskExecutor)"]
    Registry["Allowlisted ToolRegistry\n(Schema Validation + Backend Approval Check)"]
    MCP["MCPClientService (stdio)\n(Persistent Managed ClientSession)"]
    Server["agentos-mcp-server\n(Isolated Subprocess)"]
    Tools["Sandboxed Tools\n(web_search, csv_analyzer, chart_generator, pdf, excel)"]

    Browser -->|"HTTPS / HttpOnly Cookie / Bearer JWT"| Proxy
    Proxy --> Gateway
    Gateway --> DB
    Gateway --> Redis
    Gateway --> Bus
    Gateway --> Graph
    Graph --> DB
    Graph --> Bus
    Graph --> Registry
    Registry -->|"MCP_ENABLED=true"| MCP
    Registry -->|"Fallback / Disabled"| Tools
    MCP -->|"JSON-RPC over stdio"| Server
    Server --> Tools
```

## Multi-Agent & HITL Workflow

```mermaid
flowchart LR
    Start(["Task Submitted"]) --> Discover["MCP Discovery\n(tool_discovered SSE)"]
    Discover --> Planner["Planner Agent\n(Decompose & Route)"]

    Planner -->|"Research Selected"| Research["Research Agent\n(web_search + SSRF Guard)"]
    Planner -->|"CSV / Analysis Selected"| Analysis["Analysis Agent\n(Pandas + Matplotlib)"]
    Planner -->|"Simple Task"| Gate

    Research --> Gate{"HITL Approval\nRequired?"}
    Analysis --> Gate

    Gate -->|"Yes: Pause"| Await["Awaiting Approval\n(Persisted ApprovalRequest)"]
    Await -->|"Operator Approves"| Executor["Executor Agent\n(Synthesize + Draft PDF/XLSX)"]
    Await -->|"Operator Rejects"| Cancelled(["Cancelled\n(Zero Artifacts)"])
    Gate -->|"No"| Executor

    Executor --> Verifier["Verifier Agent\n(Deterministic + LLM Audit)"]
    Verifier -->|"Issues Found & Retries Left"| Executor
    Verifier -->|"Passed"| Stamp["Final Stamp & Persist\n(Verified PDF / XLSX)"]
    Stamp --> Done(["Completed"])
```

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the full module breakdown.

---

## Technology Stack

| Layer | Technologies |
| :--- | :--- |
| **Frontend** | React 18, TypeScript, Vite 6, Tailwind CSS, Framer Motion, Lucide React, Recharts, `@xyflow/react`, Three.js (`@react-three/fiber`) |
| **Backend** | Python 3.13, FastAPI, Pydantic v2, SQLAlchemy 2.x, SQLite (WAL), PyJWT (`HS256` & OIDC `RS256` JWKS), Redis (optional) |
| **AI & Protocol** | LangGraph, Google Gemini (`google-genai`), Model Context Protocol (`mcp` SDK `stdio` transport) |
| **Data & Reports** | Pandas, NumPy, Matplotlib, ReportLab, OpenPyXL, PyPDF, `ddgs` / Tavily / Serper |
| **Deployment & CI** | Multi-stage Dockerfiles, Docker Compose, Nginx TLS reverse proxy, GitHub Actions CI |

---

## Installation & Quickstart

### 1. Configure Environment
```bash
cp .env.example .env
# Edit .env and set GEMINI_API_KEY, DEMO_MODE=false, MCP_ENABLED=true
```
> Without `GEMINI_API_KEY`, AgentOS runs strictly in clearly labeled **Demo Mode** instead of simulating live AI.

### 2. Local Setup (Windows / macOS / Linux)
```powershell
# Backend
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1    # Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
uvicorn main:app --host 127.0.0.1 --port 8000

# Frontend (new terminal)
cd frontend
npm install                     # On Windows if npm.ps1 shim conflicts, run npm.cmd
npm run dev
```
Open **`http://127.0.0.1:5173/`** and click **Launch Dashboard** to create the initial **Workspace Administrator** account (no hardcoded passwords exist).

### 3. Docker Compose Setup
```bash
cp .env.production.example .env
# Set GEMINI_API_KEY, AUTH_JWT_SECRET (48+ chars), and CORS_ORIGINS
docker compose up -d --build
```
See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) for HTTPS reverse-proxy setup (`deploy/nginx-https.conf`) and operational notes.

---

## Usage Examples

- **Autonomous Web Research:** Submit *"Research recent Model Context Protocol adoption trends and generate a cited PDF brief"* (`Research`) → `Planner` routes `web_search` via MCP `stdio`, `Research` extracts verified public URLs, `Executor` + `Verifier` export a cited ReportLab PDF.
- **CSV Dataset Intelligence:** Upload `backend/tests/fixtures/sample_sales.csv` in **New Task**, select `Data Analysis`, and submit *"Analyze revenue totals and product leaders and export PDF and Excel reports"* → Pandas computes exact totals, Matplotlib renders charts, and OpenPyXL builds a 6-tab formula-driven `.xlsx` workbook alongside the PDF.
- **Human-in-the-Loop Governance:** Keep **Require Human-in-the-Loop approval** enabled → workflow pauses at `awaiting_approval` until an authorized Operator/Admin approves or rejects via the modal or `/approvals`.

---

## Screenshots

All 12 screenshots below were captured directly from a live local **AgentOS** session in Chrome (`assets/screenshots/`) with personal identifiers redacted:

| # | Screen | Preview |
| :--- | :--- | :--- |
| 1 | **Landing Page** (`/`) — Hero, 3D robot mascot, and `API: Live` header badge | ![AgentOS Landing Page](assets/screenshots/01-landing-page.png) |
| 2 | **Login Page** (`/dashboard`, signed out) — JWT / OIDC authentication gate | ![AgentOS Login Page](assets/screenshots/02-login-page.png) |
| 3 | **Mission Control Dashboard** (`/dashboard`) — KPIs, live workflow, logs, and output preview | ![Mission Control Dashboard](assets/screenshots/03-mission-control-dashboard.png) |
| 4 | **AI Agents & MCP Tools** (`/agents`) — 5 LangGraph agents and `CONNECTED · STDIO` MCP registry | ![AI Agents & MCP Tools](assets/screenshots/04-ai-agents-mcp-tools.png) |
| 5 | **Live Execution Workflow** (`/workflow`) — Interactive React Flow DAG and real-time tool runs | ![Live Execution Workflow](assets/screenshots/05-live-execution-workflow.png) |
| 6 | **Human Approval Center** (`/approvals`) — Backend HITL gate, decisions, and audit trail | ![Human Approval Center](assets/screenshots/06-human-approval-center.png) |
| 7 | **CSV Analysis & Data Visualizations** (`/workflow`) — Deterministic Pandas summary & Recharts | ![CSV Analysis & Visualizations](assets/screenshots/07-csv-analysis-visualizations.png) |
| 8 | **Execution History** (`/history`) — Persistent SQLite task runs with Live/Demo tags | ![Execution History](assets/screenshots/08-execution-history.png) |
| 9 | **Analytics Dashboard** (`/analytics`) — Database-computed telemetry and workflow breakdown | ![Analytics Dashboard](assets/screenshots/09-analytics-dashboard.png) |
| 10 | **Reports & Downloads** (`/reports`) — Verified PDF & Excel deliverables ready to preview/download | ![Reports & Downloads](assets/screenshots/10-reports-downloads.png) |
| 11 | **Generated PDF Report** (`rpt_292753e33d8e.pdf`) — Multi-page ReportLab deliverable in Chrome viewer | ![Generated PDF Report](assets/screenshots/11-generated-pdf-report.png) |
| 12 | **Generated Excel Workbook** (`rpt_38a841d827d6.xlsx`) — Verified XLSX deliverable in-app preview modal | ![Generated Excel Workbook](assets/screenshots/12-generated-excel-workbook.png) |

> See [docs/DEMO_AND_SCREENSHOTS.md](docs/DEMO_AND_SCREENSHOTS.md) for the live demonstration script and recapture instructions (including opening `.xlsx` files directly in Excel or LibreOffice Calc).

---

## Security & API Documentation

- **Security Architecture & Auth Checklist:** [docs/SECURITY.md](docs/SECURITY.md)
- **REST & SSE API Reference:** [docs/API.md](docs/API.md)
- **Deployment & Reverse Proxy Guide:** [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)
- **Portfolio, Resume Bullets & Interview Q&A:** [docs/PORTFOLIO_AND_INTERVIEW.md](docs/PORTFOLIO_AND_INTERVIEW.md)

---

## Testing

```powershell
# Backend unit, integration, MCP, HITL, security & auth suite (35 tests)
cd backend
.\.venv\Scripts\python.exe -m pytest tests -v --tb=short

# Frontend TypeScript & production bundle verification
cd frontend
npm run typecheck
npm run build
```

---

## Pending Verification & Known Limitations

- **Docker & HTTPS Live Verification Pending:** `docker` is not installed on the local development workstation, so `docker compose up -d --build` and live TLS reverse-proxy (`deploy/nginx-https.conf`) termination must be verified on a Docker/Linux host before public internet deployment.
- **Single-Node SQLite:** SQLite WAL handles single-instance deployments cleanly; multi-replica horizontal scaling requires switching `DATABASE_URL` to PostgreSQL.
- **External OIDC Redirects:** AgentOS verifies OIDC JWTs via JWKS (`POST /api/auth/oidc/token` & Bearer); interactive browser OAuth PKCE redirects should be wired to your IdP's SPA login flow if deploying external SSO.
