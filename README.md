<div align="center">

![AgentOS Header Banner](assets/agentos-banner.svg)

**Autonomous Multi-Agent AI Orchestration · Model Context Protocol (`MCP`) · Human-in-the-Loop Governance · Deterministic Analytics**

[![AgentOS CI](https://github.com/madhaiyanmadhaiyan2007-lab/agentos-multi-agent-platform/actions/workflows/ci.yml/badge.svg)](https://github.com/madhaiyanmadhaiyan2007-lab/agentos-multi-agent-platform/actions/workflows/ci.yml)
![Python 3.13](https://img.shields.io/badge/Python-3.13-3776AB?style=flat-square&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=flat-square&logo=fastapi&logoColor=white)
![LangGraph](https://img.shields.io/badge/LangGraph-Orchestration-6D28D9?style=flat-square)
![Google Gemini](https://img.shields.io/badge/Google-Gemini-4285F4?style=flat-square&logo=google&logoColor=white)
![MCP stdio](https://img.shields.io/badge/MCP-stdio%20Server-0EA5E9?style=flat-square)
![React 18](https://img.shields.io/badge/React-18-61DAFB?style=flat-square&logo=react&logoColor=black)
![TypeScript](https://img.shields.io/badge/TypeScript-5.6-3178C6?style=flat-square&logo=typescript&logoColor=white)
![SQLite & Redis](https://img.shields.io/badge/SQLite%20WAL%20%7C%20Redis-003B57?style=flat-square&logo=sqlite&logoColor=white)
![Docker Ready](https://img.shields.io/badge/Docker-Compose-2496ED?style=flat-square&logo=docker&logoColor=white)

> *Note: Because this repository is currently private, the CI status badge renders when signed into GitHub with repository access.*

</div>

---

## Overview

**AgentOS** is a full-stack autonomous multi-agent AI platform built with **FastAPI, LangGraph, Google Gemini, Model Context Protocol (MCP), React 18, and TypeScript**. It transforms natural-language objectives and uploaded CSV datasets into structured execution plans, coordinates five specialized agents with real-time **Server-Sent Events (SSE)** telemetry, enforces database-backed **Human-in-the-Loop (HITL)** approval gates, and exports verified **PDF** and **Excel (`.xlsx`)** deliverables.

<div align="center">

![AgentOS Landing Page](assets/screenshots/01-landing-page.png)

*Landing Overview featuring specialized agent cards, live API telemetry indicator, and a Three.js robot mascot (`http://127.0.0.1:5173/`).*

</div>

---

## Key Features & Technical Highlights

- **Conditional 5-Agent LangGraph Orchestration:** `Planner → Research → Analysis → Executor → Verifier` with shared `AgentState`, conditional edge routing (skipping unused agents to cut latency and token cost), bounded revision loops, and exponential-backoff `Retry-After` recovery on transient Gemini `429`/`503` responses.
- **Official Model Context Protocol (MCP) Integration:** Dedicated `agentos-mcp-server` over `stdio` JSON-RPC managed by an event-loop-safe persistent `ClientSession`, enforcing `MCP_ALLOWED_SERVERS` and `ToolRegistry` allowlists with clean fallback when MCP is disabled.
- **Zero-Hallucination Deterministic Analytics & Exports:**
  - **CSV Analysis (`csv_analyzer`):** Exact Pandas & NumPy profiling, aggregations, correlations, trends, and outlier detection computed deterministically before LLM synthesis.
  - **Visualizations (`chart_generator`):** Automated Matplotlib PNG charts paired with interactive frontend Recharts dashboards.
  - **Deliverables (`pdf_report_generator`, `excel_report_generator`):** ReportLab multi-page PDFs (using atomic `KeepTogether` pagination so chart headings never orphan from visuals) and multi-sheet OpenPyXL `.xlsx` workbooks with live Excel formulas, embedded charts, and formula-injection sanitization.
- **Backend-Enforced Human-in-the-Loop (HITL) Governance:** Database-persisted `ApprovalRequest` checkpoints pause workflows at `awaiting_approval` until an authorized Operator/Admin approves or rejects, guarded by atomic `WHERE status = 'pending'` SQL updates (`409 Conflict` replay protection) and immutable `AuditLog` entries.
- **Defense-in-Depth Security & Auth Architecture:**
  - **Auth & RBAC:** `PBKDF2-SHA256` (`310,000` iterations) local accounts + OIDC `RS256`/`ES256` JWKS verification, `HttpOnly` `SameSite=Lax` cookies + Bearer JWTs, JTI logout revocation, `Admin` / `Operator` / `Viewer` RBAC, and strict cross-tenant / owner IDOR enforcement (`assert_resource_access`).
  - **Guards:** SSRF IPv4/IPv6 + URL-credential filtering (`web_search`), delimiter-escaped untrusted content wrappers (`<untrusted_input>`, `<untrusted_external_sources>`), magic/NUL-byte upload inspection, `X-Content-Type-Options` / `X-Frame-Options` headers, request body limits, and Redis-backed sliding-window rate limiting (with in-memory fallback).
- **Real-Time Observability & Route-Split Dark UI:** Live SSE streaming (`/api/tasks/{id}/events`) with atomic sticky lifecycle replay, interactive `@xyflow/react` workflow DAG, `React.lazy` route splitting, and clear Demo vs. Live execution labeling.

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
│   ├── services/                 # Auth/RBAC, Gemini client, LangGraph live/demo executors, SSE bus, security
│   ├── tools/                    # web_search, csv_analyzer, chart_generator, pdf_generator, excel_generator
│   ├── workflows/                # LangGraph StateGraph wiring & AgentState definitions
│   └── tests/                    # 35 automated pytest tests + synthetic CSV test fixture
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
| **Backend** | Python 3.13, FastAPI, Pydantic v2, SQLAlchemy 2.x, SQLite (WAL), PyJWT (`HS256` & OIDC `RS256` JWKS), Redis 7 (optional) |
| **AI & Protocol** | LangGraph, Google Gemini (`google-genai`), Model Context Protocol (`mcp` SDK `stdio` transport) |
| **Data & Exports** | Pandas, NumPy, Matplotlib, ReportLab, OpenPyXL, PyPDF, `ddgs` / Tavily / Serper |
| **Deployment & CI** | Multi-stage Dockerfiles, Docker Compose, Nginx TLS reverse proxy, GitHub Actions CI |

---

## Installation & Quickstart

### 1. Configure Environment
```bash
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

## Implemented Status vs. Pending Production Readiness

| Area | Implemented & Verified | Pending Before Public Production |
| :--- | :--- | :--- |
| **Orchestration & MCP** | 5-agent LangGraph routing, conditional skipping, `Retry-After` backoff, persistent MCP `stdio` server & fallback (`35/35` pytest tests passing locally) | — |
| **Auth, RBAC & Multi-Tenancy** | `PBKDF2-SHA256`, `HttpOnly` JWT cookies + Bearer headers, JTI logout revocation, `Admin`/`Operator`/`Viewer` RBAC, IDOR checks, JWKS `RS256` OIDC token verification | Wire interactive SPA OAuth2 PKCE login redirects if integrating an external IdP |
| **Security & Data Safety** | Security headers, SSRF IPv4/IPv6 blocks, formula-injection neutralization, upload validation, secret redaction, `0` high/moderate npm vulnerabilities | Verify live TLS termination via [deploy/nginx-https.conf](deploy/nginx-https.conf) on a Linux host |
| **Infrastructure & Scaling** | Multi-stage Dockerfiles, Compose health checks, non-root backend user, Redis sliding-window rate limiter, GitHub Actions CI | Run `docker compose up -d --build` on a Docker host; migrate `DATABASE_URL` from SQLite WAL to PostgreSQL for multi-replica scaling |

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
| 8 | **Execution History** (`/history`) — Persistent SQLite task runs with Live/Demo tags | ![Execution History](assets/screenshots/08-execution-history.png) |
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
# Backend unit, integration, MCP, HITL, security & auth suite (35 tests)
cd backend
.\.venv\Scripts\python.exe -m pytest tests -v --tb=short

# Frontend TypeScript & production bundle verification
cd frontend
npm run typecheck
npm run build
```
