# AgentOS — System Architecture & Multi-Agent Workflow

## 1. System Architecture Diagram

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

---

## 2. Multi-Agent Workflow & HITL Governance Diagram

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

---

## 3. Core Architectural Layers

1. **Presentation & Real-Time UI (`frontend/`):**
   - Route-split (`React.lazy`) React 18 SPA with dark glassmorphism design, reduced-motion support, and WebGL 3D mascot (`RobotMascot3D`).
   - Cookie-authenticated `EventSource` SSE streaming (`AgentOSContext`) updating `LiveWorkflowPage` (React Flow), `MissionControlPage`, and `ApprovalModal` in real time.
2. **API & Security Gateway (`backend/main.py`, `backend/api/`, `backend/services/auth.py`):**
   - `SecurityHeadersMiddleware`, `RequestSizeLimitMiddleware`, `RateLimitMiddleware` (Redis or in-memory), strict `CORSMiddleware`, and sanitized 500 error responses.
   - `PBKDF2-SHA256` local auth + OIDC `RS256` JWKS verification, `HttpOnly` JWT cookies, JTI revocation, RBAC (`admin`, `operator`, `viewer`), and tenant/owner IDOR isolation.
3. **Orchestration & Resilience (`backend/workflows/`, `backend/agents/`, `backend/services/live_executor.py`):**
   - Shared `AgentState` in LangGraph with conditional routing, bounded revision loops, transient Gemini `503`/`429` exponential backoff with `Retry-After`, and preserved draft verification resume.
4. **Tooling & MCP (`backend/tools/`, `backend/mcp_server/`, `backend/services/mcp_service.py`):**
   - Official `mcp` Python SDK `stdio` server (`agentos-mcp-server`) managed by an event-loop-safe owner task inside FastAPI `lifespan`, enforcing `MCP_ALLOWED_SERVERS` and `ToolRegistry` allowlists.
