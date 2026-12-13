# AgentOS — Implementation Plan & Prerequisites

**Project:** AgentOS — An Autonomous Multi-Agent AI System for Intelligent Task Automation  
**Developer:** Madhaiyan  

---

## 1. Environment Inspection & Prerequisites

### Detected Environment
- **Workspace:** `d:\downloads\AgentOS` (initialized empty)
- **Python:** `3.13.2` (`pip 24.3.1`, `venv` available)
- **Node.js:** `v26.15.0`
- **npm:** `11.21.3` (Note: On this machine, `C:\Program Files\nodejs\node_modules\npm\bin` precedes `C:\Program Files\nodejs\` in `PATH`, causing bare `npm` in PowerShell to invoke the broken `npm.ps1` shim. Invoking `C:\Program Files\nodejs\npm.cmd` works reliably; user should place `C:\Program Files\nodejs\` before `...\npm\bin` in Windows PATH for convenience.)
- **Git:** `2.56.1.windows.2`

### Missing / External Prerequisites (User-Supplied Later)
1. **Google Gemini API Key (`GEMINI_API_KEY`)**: Required in `.env` for live LLM execution in Phase 4+. Without it, AgentOS runs strictly in clearly labeled **Demo Mode** (never silently simulating live AI).
2. **Optional Search API Key (`TAVILY_API_KEY`)**: Optional for enhanced web search; keyless DuckDuckGo / curated fallback with explicit source attribution will be supported as baseline.
3. **Windows `PATH` adjustment (optional quality-of-life)**: Move `C:\Program Files\nodejs\` above `C:\Program Files\nodejs\node_modules\npm\bin` so `npm` works without `.cmd`.

---

## 2. Architecture Overview

- **Frontend (`frontend/`)**: React 18 + Vite + TypeScript + Tailwind CSS + Framer Motion + Lucide React + Recharts + `@xyflow/react` (React Flow) + Three.js (`@react-three/fiber` / `three`).
- **Backend (`backend/`)**: FastAPI + Pydantic v2 + SQLAlchemy 2.x + SQLite + LangGraph + `google-genai` + Pandas + ReportLab + OpenPyXL + SSE (`sse-starlette` / FastAPI `StreamingResponse`).
- **Security**: Backend-only secrets, upload size & extension validation, untrusted web content sanitization, tool allowlists, no arbitrary shell execution, human-in-the-loop approval gates, and explicit Demo vs. Production telemetry separation.

---

## 3. Eight-Phase Implementation Roadmap

### Phase 1: Environment Setup & Project Scaffolding (Current)
- Create modular directory tree (`frontend/`, `backend/{agents,tools,workflows,api,database,models,services,tests}`, `docs/`, `assets/`).
- Create `.gitignore`, `.env.example`, `README.md`, and `docs/IMPLEMENTATION_PLAN.md`.
- Initialize `backend/` Python virtual environment (`.venv`), `requirements.txt`, `config.py`, `main.py` (`/api/health`), and `tests/test_setup.py`.
- Initialize `frontend/` Vite + React + TypeScript + Tailwind CSS project with all required UI, charting, workflow, motion, and 3D dependencies installed and building cleanly.
- Verify health check endpoint, pytest smoke test, and Vite production build.

### Phase 2: Premium Frontend UI (Reference-Matched)
- Implement design system (`#080B16`, `#111827`, `#8B5CF6`, `#38BDF8`, `#10B981`, `#F8FAFC`), glassmorphism cards, animated gradient borders, neural network canvas background, reduced-motion support, and collapsible sidebar.
- Build floating 3D AI robot mascot (Three.js / R3F lightweight component with fallback).
- Implement all 10 pages with smooth routing & transitions:
  1. Landing Page
  2. Mission Control Dashboard (matching the reference layout)
  3. New Task Workspace
  4. AI Agents Management
  5. Live Execution Workflow (React Flow interactive graph)
  6. Execution History
  7. Analytics Dashboard
  8. Knowledge Base
  9. Reports & Downloads
  10. Settings
- Wire initial clearly labeled demo/empty-state placeholders while keeping real telemetry schema ready.

### Phase 3: FastAPI Backend & SQLite Database
- Design SQLAlchemy models (`Task`, `ExecutionStep`, `ExecutionLog`, `Artifact`, `KnowledgeDocument`, `ApprovalRequest`, `AgentConfig`, `AppSetting`).
- Create Pydantic request/response schemas and database session/migration bootstrap.
- Build REST APIs: tasks CRUD, file uploads (CSV/docs with strict validation), real analytics aggregation (zero fabricated stats), execution history, artifacts download, knowledge base indexing, and settings/mode status.

### Phase 4: Gemini API & LangGraph Multi-Agent Integration
- Implement shared `AgentState` in `backend/workflows/state.py`.
- Implement 5 LangGraph agents (`Planner`, `Research`, `Analysis`, `Executor`, `Verifier`) with structured JSON outputs, conditional routing (skipping unused agents), bounded retries, cancellation flags, and clear Demo Mode fallback when `GEMINI_API_KEY` is absent or `DEMO_MODE=true`.

### Phase 5: Web Research, CSV Analysis & Report Generation Tools
- **Workflow A (Autonomous Research)**: Search tool integration with source validation, citation extraction, and cited ReportLab PDF generation.
- **Workflow B (Intelligent Data Analysis)**: Pandas dataset profiling, summary statistics, anomaly/trend detection, chart series generation, and downloadable PDF + Excel (`.xlsx`) reports.
- **Workflow C (Automated Report Generation)**: Document/text ingestion, structured synthesis, verification pass, and formatted PDF/Excel export.

### Phase 6: Real-Time Workflow, MCP & Human-in-the-Loop Approval
- Implement Server-Sent Events (SSE) stream (`/api/tasks/{id}/events`) broadcasting observable agent state transitions, progress %, tool call summaries, and log lines.
- Implement Human-in-the-Loop (HITL) approval pause/resume checkpoints before consequential external actions or report finalization.
- Add MCP server/tool registry & allowlisted MCP client adapter for extensible tool execution.

### Phase 7: Testing, Security & Performance Optimization
- Unit and integration tests (`pytest`) for state routing, upload validation, tool allowlists, SQLite telemetry accuracy, report generation, and SSE lifecycle.
- Frontend TypeScript typecheck, production bundle audit, accessibility & contrast checks, and reduced-motion verification.
- Security audit: input sanitization, path traversal prevention on artifact downloads, rate-limit handling, and secret-leak checks.

### Phase 8: GitHub Documentation & Deployment
- Complete `README.md` with architecture diagrams, screenshots section, installation, testing, API docs, and accurate resume bullet points.
- Add `docs/ARCHITECTURE.md`, `docs/API.md`, `docs/DEPLOYMENT.md`, and optional `Dockerfile` / `docker-compose.yml` for containerized deployment.
