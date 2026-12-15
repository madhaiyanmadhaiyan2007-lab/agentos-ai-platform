<div align="center">

![AgentOS Header Banner](assets/agentos-banner.svg)

**Autonomous Multi-Agent AI Orchestration · Model Context Protocol (`MCP`) · Human-in-the-Loop Governance · Deterministic Analytics**

[![Live Demo](https://img.shields.io/badge/Live%20Demo-agentos--ai--platform-10B981?style=flat-square&logo=render&logoColor=white)](https://agentos-ai-platform.onrender.com)
[![AgentOS CI](https://github.com/madhaiyanmadhaiyan2007-lab/agentos-ai-platform/actions/workflows/ci.yml/badge.svg)](https://github.com/madhaiyanmadhaiyan2007-lab/agentos-ai-platform/actions/workflows/ci.yml)
![Python 3.13](https://img.shields.io/badge/Python-3.13-3776AB?style=flat-square&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=flat-square&logo=fastapi&logoColor=white)
![LangGraph](https://img.shields.io/badge/LangGraph-Orchestration-6D28D9?style=flat-square)
![Google Gemini](https://img.shields.io/badge/Google-Gemini-4285F4?style=flat-square&logo=google&logoColor=white)
![MCP stdio](https://img.shields.io/badge/MCP-stdio%20Server-0EA5E9?style=flat-square)
![React 18](https://img.shields.io/badge/React-18-61DAFB?style=flat-square&logo=react&logoColor=black)
![TypeScript](https://img.shields.io/badge/TypeScript-5.6-3178C6?style=flat-square&logo=typescript&logoColor=white)
![Neon Postgres & SQLite](https://img.shields.io/badge/Neon%20PostgreSQL%20%7C%20SQLite-4169E1?style=flat-square&logo=postgresql&logoColor=white)
![Docker & Render](https://img.shields.io/badge/Docker%20%7C%20Render-2496ED?style=flat-square&logo=docker&logoColor=white)

**Live Portfolio Deployment:** [https://agentos-ai-platform.onrender.com](https://agentos-ai-platform.onrender.com)

</div>

---

## Overview

**AgentOS** is a full-stack autonomous multi-agent AI platform built with **FastAPI, LangGraph, Google Gemini, Model Context Protocol (MCP), React 18, and TypeScript**. It transforms natural-language objectives and uploaded CSV datasets into structured execution plans, coordinates five specialized agents with real-time **Server-Sent Events (SSE)** telemetry, enforces database-backed **Human-in-the-Loop (HITL)** approval gates, and exports verified **PDF** and **Excel (`.xlsx`)** deliverables.

<div align="center">

![AgentOS Landing Page](assets/screenshots/01-landing-page.png)

*Landing Overview featuring specialized agent cards, live API telemetry indicator, and a Three.js robot mascot (`http://127.0.0.1:5173/`).*

</div>

---

## Live Portfolio Demo

- **Live URL:** [https://agentos-ai-platform.onrender.com](https://agentos-ai-platform.onrender.com)
- **Architecture:** Single-origin unified Docker container (React 18 SPA + FastAPI) running on **Render Free Web Service** backed by **Neon Serverless PostgreSQL**, with CI/CD automated via GitHub Actions.

### Restricted Read-Only Recruiter Access
1. Open **[https://agentos-ai-platform.onrender.com](https://agentos-ai-platform.onrender.com)** and click **Launch Dashboard**.
2. Sign in with the read-only demo email **`recruiter-demo@agentos.local`** and the demo viewer password provided on your resume / portfolio note *(credentials are injected strictly via cloud environment variables and never stored in Git)*.
3. **Explore Pre-Seeded Synthetic Deliverables (`recruiter-demo` tenant):**
   - **Data Analysis (`DEMO-PORTFOLIO-SALES`):** Deterministic Pandas sales summary, Matplotlib visualizations, inline-previewable ReportLab PDF, and formula-sanitized OpenPyXL `.xlsx` downloads.
   - **Architecture Research (`DEMO-PORTFOLIO-RESEARCH`):** Multi-agent workflow graph, tool execution telemetry, and verified PDF brief.
   - **HITL Showcase (`DEMO-PORTFOLIO-HITL`):** Paused Human-in-the-Loop checkpoint visible in **Approval Center**.
4. **Enforced Security Boundaries:** Public self-registration is disabled (`403 Forbidden`), all `recruiter-demo` records are tenant-isolated from administrative workspaces, UI execution/upload controls are disabled for `viewer` roles, and write, execution, upload, approval-decision, discovery, and admin endpoints reject `viewer` requests with `403 Forbidden`.

### Recruiter Demo vs. Admin-Only Live Gemini AI

| Mode | Who / Where Active | Capabilities & Guardrails |
| :--- | :--- | :--- |
| **Restricted Recruiter Demo (`viewer`)** | `recruiter-demo@agentos.local` on Render | Strictly **read-only** (`403 Forbidden` on writes/executions); inspects pre-seeded analytics, workflow graphs, inline PDF previews, Excel exports, and audit trails in an isolated tenant. |
| **Admin-Only Live Gemini AI (`DEMO_MODE=false`)** | Authorized **Admin** accounts on Render (`render_free`) or local/Docker | Restricted strictly via `LIVE_AI_ADMIN_ONLY=true` (`403` for `operator`/`viewer`); runs 5-agent **LangGraph** synthesis on Gemini with an atomic **`15` live tasks/day** database quota (`429`) and a hard **`12` model calls/task** cap across retries/resumes. |
| **Deterministic Demo Fallback (`DEMO_MODE=true`)** | Local dev / tests without `GEMINI_API_KEY` | Zero external LLM cost; simulates the 5-agent SSE lifecycle and writes clearly labeled synthetic Markdown previews while preserving full auth, RBAC, and HITL flows. |

> **Render Free & Neon PostgreSQL Architecture:** AgentOS runs in a unified single-origin Docker container on Render's free plan (`DEPLOYMENT_PROFILE=render_free`, `MCP_ENABLED=false` to stay well under `512 MB` RAM) paired with **Neon Serverless PostgreSQL** (`postgresql+psycopg` with `pool_pre_ping`). Render Free spins down after `15` minutes of inactivity (~`30–50s` cold wake) and clears local container disks on restart; Neon persists accounts, quotas, tasks, and audit logs while startup seeding regenerates demo artifacts.

---

## Key Features & Technical Highlights

- **Conditional 5-Agent LangGraph Orchestration & Cost Guardrails:** `Planner → Research → Analysis → Executor → Verifier` with shared `AgentState`, conditional edge routing (skipping unused agents to cut latency and token cost), per-stage call reservations (`StageBudgetPolicy`), early `404`/`503` fallback switching to `gemini-3.1-flash-lite`, bounded exponential-backoff `Retry-After` recovery on `429`/`5xx`, atomic **15 live tasks/day** persistence (`DailyLiveQuota`), cumulative **12 model calls/task** ceiling (`ModelCallBudget`), unverified draft PDF/Excel preservation + authorized resumption, and categorized dashboard error badges.
- **Official Model Context Protocol (MCP) Integration:** Dedicated `agentos-mcp-server` over `stdio` JSON-RPC locally (`MCP_ENABLED=true`) managed by an event-loop-safe persistent `ClientSession`, enforcing `MCP_ALLOWED_SERVERS` and `ToolRegistry` allowlists with clean fallback under lightweight `render_free` cloud deployment.
- **Zero-Hallucination Analytics, Bounded Web Search & Professional PDF/Excel Deliverables:**
  - **Resilient Web Research (`web_search`):** Pinned fast `duckduckgo,bing` engine queries within a strict `<= 13s` search budget (well under the `25s` tool registry cap) plus zero-cost async JSON fallbacks (**Wikipedia MediaWiki API** and **DuckDuckGo Instant Answer API**), strict SSRF URL filtering, zero fabricated citations, and honest limitation + score capping (`<= 82`) when external search is unavailable.
  - **CSV Analysis (`csv_analyzer`) & Charts (`chart_generator`):** Exact Pandas & NumPy profiling, aggregations, correlations, trends, and outlier detection paired with Matplotlib PNG charts and interactive frontend Recharts dashboards.
  - **Professional PDF & Excel Exports (`pdf_report_generator`, `excel_report_generator`):** Automatic PDF generation for research/educational briefs with structured `code_examples` line arrays, semantics-preserving multiline code formatting across Java/Python/C/C++/C#/JS/TS/SQL/Go/Rust (`9.5pt` `#000000` high-contrast cards), `6`-line chunk pagination, `keepWithNext` captions, `KeepTogether` sections preventing single-line orphan pages, inline browser PDF preview (`?inline=true` with `X-Frame-Options: SAMEORIGIN` strictly on authorized PDFs), and formula-sanitized OpenPyXL `.xlsx` workbooks.
- **Backend-Enforced Human-in-the-Loop (HITL) Governance:** Database-persisted `ApprovalRequest` checkpoints pause workflows at `awaiting_approval` until an authorized Operator/Admin approves or rejects, guarded by atomic `WHERE status = 'pending'` SQL updates (`409 Conflict` replay protection) and immutable `AuditLog` entries.
- **Defense-in-Depth Security & Auth Architecture:**
  - **Auth & RBAC:** `PBKDF2-SHA256` (`310,000` iterations) local accounts + OIDC `RS256`/`ES256` JWKS verification, `HttpOnly` `SameSite=Lax` cookies + Bearer JWTs, JTI logout revocation, `Admin` / `Operator` / `Viewer` RBAC (`LIVE_AI_ADMIN_ONLY=true`), and strict cross-tenant / owner IDOR enforcement (`assert_resource_access`).
  - **Guards:** SSRF IPv4/IPv6 + URL-credential filtering (`web_search`), delimiter-escaped untrusted content wrappers (`<untrusted_input>`, `<untrusted_external_sources>`), magic/NUL-byte upload inspection, `X-Content-Type-Options` / `X-Frame-Options` headers, request body limits, and Redis-backed sliding-window rate limiting (with in-memory fallback).
- **Real-Time Observability & Route-Split Dark UI:** Live SSE streaming (`/api/tasks/{id}/events`) with atomic sticky lifecycle replay & `15s` keepalives, interactive `@xyflow/react` workflow DAG, `React.lazy` route splitting, and inline PDF preview modals on Mission Control and Reports.
- **Unified PaaS & CI/CD Delivery:** Multi-stage root [Dockerfile](Dockerfile) + [render.yaml](render.yaml) deploy React + FastAPI under a single HTTPS origin on Render + Neon PostgreSQL (`postgresql+psycopg` with `pool_pre_ping`), validated on every push by GitHub Actions CI (`pytest`, `tsc`, `vite build`, `npm audit`, Docker Compose, and unified image builds).

---

## System Architecture

```mermaid
flowchart TB
    Browser["React 18 + TypeScript SPA\n(Vite / React Flow / Recharts / Three.js)"]
    Proxy["Vite Dev Proxy or Nginx Reverse Proxy\n(TLS 1.2+ / Unbuffered SSE / Security Headers)"]
    Gateway["FastAPI Security Gateway\n(CORS / Rate Limiter / Size Bounds / JWT & OIDC RBAC)"]
    DB["Neon PostgreSQL / SQLite WAL\n(Users, Quotas, Tasks, Approvals, Audits, Reports)"]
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

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the detailed layer-by-layer breakdown.

---

## Project Structure

```text
AgentOS/
├── .github/workflows/ci.yml      # GitHub Actions CI (pytest, tsc/vite/npm audit, Docker Compose build)
├── .env.example                  # Safe local development configuration template
├── .env.production.example       # Hardened production configuration template
├── docker-compose.yml            # Multi-service orchestration (Redis, FastAPI backend, Nginx frontend)
├── assets/
│   ├── agentos-banner.svg        # Vector project banner
│   └── screenshots/              # 12 verified, sanitized application screenshots
├── backend/
│   ├── main.py                   # FastAPI entrypoint, security middleware & lifespan manager
│   ├── config.py                 # Pydantic Settings loader (backend-only secrets)
│   ├── pytest.ini                # Cross-platform Python import path & test discovery config
│   ├── requirements.txt          # Pinned backend dependencies
│   ├── Dockerfile                # Non-root Python 3.13 production image
│   ├── agents/                   # Planner, Research, Analysis, Executor & Verifier nodes
│   ├── api/                      # REST & SSE routers (auth, tasks, approvals, reports, analytics, settings)
│   ├── database/                 # SQLAlchemy ORM models, indexes & SQLite WAL session setup
│   ├── mcp_server/               # Official MCP FastMCP stdio tool server
│   ├── services/                 # Auth/RBAC, quotas, Gemini client, executors, SSE bus, security
│   ├── tools/                    # web_search (+ Wikipedia/DDG fallbacks), csv_analyzer, charts, pdf, excel
│   ├── workflows/                # LangGraph StateGraph wiring & AgentState definitions
│   └── tests/                    # 52 automated pytest tests + synthetic CSV test fixture
├── deploy/
│   └── nginx-https.conf          # Production TLS reverse proxy reference configuration
├── docs/
│   ├── API.md                    # REST & SSE API reference
│   ├── ARCHITECTURE.md           # Architecture & multi-agent orchestration reference
│   ├── DEMO_AND_SCREENSHOTS.md   # Interview walkthrough script & screenshot guide
│   ├── DEPLOYMENT.md             # Local & Docker deployment runbook
│   ├── PORTFOLIO_AND_INTERVIEW.md# Resume bullets & technical Q&A
│   └── SECURITY.md               # Security controls & pre-deployment hardening notes
└── frontend/
    ├── Dockerfile                # Multi-stage Node 22 build -> Nginx 1.27 Alpine runtime
    ├── nginx.conf                # Frontend SPA & SSE reverse-proxy config
    ├── package.json              # React 18, TypeScript, Vite, Tailwind, React Flow, Recharts, Three.js
    └── src/                      # Route-split pages, components, AuthGate, SSE context & API client
```

---

## Technology Stack

| Layer | Technologies |
| :--- | :--- |
| **Frontend** | React 18, TypeScript 5.6, Vite 6, Tailwind CSS, Framer Motion, Lucide React, Recharts, `@xyflow/react`, Three.js (`@react-three/fiber`) |
| **Backend** | Python 3.13, FastAPI, Pydantic v2, SQLAlchemy 2.x, Neon PostgreSQL (`psycopg` v3), SQLite (WAL), PyJWT (`HS256` & OIDC `RS256` JWKS), Redis 7 (optional) |
| **AI & Protocol** | LangGraph, Google Gemini (`google-genai`), Model Context Protocol (`mcp` SDK `stdio` transport) |
| **Data & Exports** | Pandas, NumPy, Matplotlib, ReportLab, OpenPyXL, PyPDF, `ddgs` / Tavily / Serper |
| **Deployment & CI** | Unified root `Dockerfile`, multi-stage Compose Dockerfiles, Render Blueprint (`render.yaml`), Nginx TLS proxy, GitHub Actions CI/CD |

---

## Installation & Quickstart

### 1. Clone & Configure Environment
```bash
git clone https://github.com/madhaiyanmadhaiyan2007-lab/agentos-ai-platform.git
cd agentos-ai-platform
cp .env.example .env
# Optional for Live AI + MCP: set GEMINI_API_KEY, DEMO_MODE=false, and MCP_ENABLED=true
```
> Without `GEMINI_API_KEY`, AgentOS runs cleanly in clearly labeled **Demo Mode** instead of simulating live AI execution. Never commit `.env` or secret files.

### 2. Local Setup (Windows / macOS / Linux)
```powershell
# Terminal 1 — Backend
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1    # Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
uvicorn main:app --host 127.0.0.1 --port 8000

# Terminal 2 — Frontend
cd frontend
npm install                     # On Windows, use npm.cmd if npm.ps1 execution policy conflicts
npm run dev
```
Open **`http://127.0.0.1:5173/`** and click **Launch Dashboard** to register the initial **Workspace Administrator** account (zero hardcoded credentials exist).

### 3. Docker Compose Setup
```bash
cp .env.production.example .env
# Set GEMINI_API_KEY, AUTH_JWT_SECRET (48+ chars), and CORS_ORIGINS
docker compose up -d --build
```
See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) for HTTPS reverse-proxy setup ([deploy/nginx-https.conf](deploy/nginx-https.conf)) and operational guidance.

---

## Usage Examples

- **Autonomous Web Research:** Submit *"Research recent Model Context Protocol adoption trends and generate a cited PDF brief"* (`Research`) → `Planner` routes `web_search` via MCP `stdio`, `Research` gathers verified public URLs, and `Executor` + `Verifier` produce a cited ReportLab PDF.
- **CSV Dataset Intelligence:** Upload [sample_sales.csv](backend/tests/fixtures/sample_sales.csv) in **New Task**, select `Data Analysis`, and prompt *"Analyze revenue totals and product leaders and export PDF and Excel reports"* → Pandas computes exact totals, Matplotlib renders charts, and OpenPyXL exports a multi-sheet formula-driven `.xlsx` workbook alongside the PDF.
- **Human-in-the-Loop Governance:** Keep **Require Human-in-the-Loop approval** enabled → execution pauses at `awaiting_approval` until an authorized Operator/Admin approves or rejects via the Approval Modal or `/approvals`.

---

## Implemented Status vs. Remaining Verification

| Area | Implemented & Verified | Remaining Checks / Future Scaling |
| :--- | :--- | :--- |
| **Orchestration, Search & PDF Deliverables** | 5-agent LangGraph conditional routing, per-stage `StageBudgetPolicy` reservations, early `503`/`404` fallback switching, `Retry-After` backoff, Admin-only Live AI (`15/day` atomic quota, `12` calls/task cap), preserved `[Unverified Draft]` PDF/Excel preview & verification resume, bounded `web_search` (`wikipedia_fallback` & DDG Instant Answer JSON fallback), ReportLab high-contrast multiline code cards + inline `SAMEORIGIN` PDF preview, persistent MCP `stdio` locally + `render_free` profile (`55/55` pytest tests passing locally) | Live production validation of the latest reliability & `12`-call budget updates awaits Render deployment and a completed Admin Live Gemini run |
| **Auth, RBAC & Multi-Tenancy** | `PBKDF2-SHA256`, `HttpOnly` JWT cookies + Bearer headers, JTI revocation, `Admin`/`Operator`/`Viewer` RBAC (`LIVE_AI_ADMIN_ONLY=true`), disabled execution UI & `403` guards for `viewer`, cross-tenant IDOR checks, JWKS `RS256` OIDC verification, isolated `recruiter-demo` viewer & registration lockdown | Wire SPA OIDC PKCE redirects if onboarding an external enterprise SSO identity provider |
| **Security & Data Safety** | Security headers (`nosniff`, global `DENY`, inline-PDF `SAMEORIGIN`), exact `CORS_ORIGINS`, proxy-aware rightmost-hop rate limiting, SSRF guards, formula-injection neutralization, `0` npm production vulnerabilities | Verify self-managed TLS termination via [deploy/nginx-https.conf](deploy/nginx-https.conf) if migrating off Render's managed HTTPS proxy |
| **Infrastructure & CI/CD** | Unified single-origin [Dockerfile](Dockerfile) + [render.yaml](render.yaml), Neon Serverless PostgreSQL (`postgresql+psycopg`), GitHub Actions CI (`55/55` backend tests, `tsc`/`vite`/`npm audit`, unified Docker build), live Render `/api/health` verified (`200 OK`) | Upgrade beyond Render Free if eliminating `15`-minute cold-start sleep or running multi-worker Redis/PostgreSQL horizontal scaling |

---

## Screenshots Showcase

All 12 screenshots below were captured from a live local **AgentOS** session in Chrome ([assets/screenshots/](assets/screenshots/)) with personal identifiers redacted:

| # | Screen | Preview |
| :--- | :--- | :--- |
| 1 | **Landing Page** (`/`) — Hero, 3D robot mascot, and `API: Live` header badge | ![AgentOS Landing Page](assets/screenshots/01-landing-page.png) |
| 2 | **Login Page** (`/dashboard`, signed out) — JWT / OIDC authentication gate | ![AgentOS Login Page](assets/screenshots/02-login-page.png) |
| 3 | **Mission Control Dashboard** (`/dashboard`) — KPIs, live workflow, logs, and output preview | ![Mission Control Dashboard](assets/screenshots/03-mission-control-dashboard.png) |
| 4 | **AI Agents & MCP Tools** (`/agents`) — 5 LangGraph agents and `CONNECTED · STDIO` MCP registry | ![AI Agents & MCP Tools](assets/screenshots/04-ai-agents-mcp-tools.png) |
| 5 | **Live Execution Workflow** (`/workflow`) — Interactive React Flow DAG and real-time tool runs | ![Live Execution Workflow](assets/screenshots/05-live-execution-workflow.png) |
| 6 | **Human Approval Center** (`/approvals`) — Backend HITL gate, decisions, and audit trail | ![Human Approval Center](assets/screenshots/06-human-approval-center.png) |
| 7 | **CSV Analysis & Data Visualizations** (`/workflow`) — Deterministic Pandas summary & Recharts | ![CSV Analysis & Visualizations](assets/screenshots/07-csv-analysis-visualizations.png) |
| 8 | **Execution History** (`/history`) — Persistent database task runs (Neon PostgreSQL / SQLite) with Live/Demo tags | ![Execution History](assets/screenshots/08-execution-history.png) |
| 9 | **Analytics Dashboard** (`/analytics`) — Database-computed telemetry and workflow breakdown | ![Analytics Dashboard](assets/screenshots/09-analytics-dashboard.png) |
| 10 | **Reports & Downloads** (`/reports`) — Verified PDF & Excel deliverables ready to preview/download | ![Reports & Downloads](assets/screenshots/10-reports-downloads.png) |
| 11 | **Generated PDF Report** (`rpt_292753e33d8e.pdf`) — Multi-page ReportLab deliverable in Chrome viewer | ![Generated PDF Report](assets/screenshots/11-generated-pdf-report.png) |
| 12 | **Generated Excel Workbook** (`rpt_38a841d827d6.xlsx`) — Verified XLSX deliverable in-app preview modal | ![Generated Excel Workbook](assets/screenshots/12-generated-excel-workbook.png) |

> See [docs/DEMO_AND_SCREENSHOTS.md](docs/DEMO_AND_SCREENSHOTS.md) for the live demonstration script and instructions for capturing Excel workbooks directly in Excel / LibreOffice Calc.

---

## Documentation & Verification

| Document | Purpose |
| :--- | :--- |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | System layers, LangGraph state flow, and MCP subprocess architecture |
| [docs/API.md](docs/API.md) | REST endpoints, Auth/RBAC routes, and real-time SSE event schemas |
| [docs/SECURITY.md](docs/SECURITY.md) | Input/SSRF/prompt-injection hardening and deployment security checklist |
| [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) | Local Windows/Linux and Docker + Nginx deployment steps |
| [docs/PORTFOLIO_AND_INTERVIEW.md](docs/PORTFOLIO_AND_INTERVIEW.md) | Resume bullet points and technical deep-dive Q&A |
| [docs/DEMO_AND_SCREENSHOTS.md](docs/DEMO_AND_SCREENSHOTS.md) | Guided demo checklist and screenshot guidelines |

### Run Verification Locally
```powershell
# Backend unit, integration, MCP, HITL, security, auth & PDF/web-search suite (55 tests)
cd backend
.\.venv\Scripts\python.exe -m pytest tests -v --tb=short

# Frontend TypeScript & production bundle verification
cd frontend
npm run typecheck
npm run build
```
