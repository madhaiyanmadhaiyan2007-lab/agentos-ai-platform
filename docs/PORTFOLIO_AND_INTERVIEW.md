# AgentOS — Portfolio Description, Resume Bullets & Interview Q&A

## 1. Portfolio Project Descriptions

### Short (GitHub Bio / Card Summary)
> **AgentOS** is an autonomous multi-agent AI platform built with **FastAPI, LangGraph, Google Gemini, Model Context Protocol (MCP), React 18, and TypeScript**—featuring deterministic CSV analytics, verified PDF/Excel exports, backend-enforced Human-in-the-Loop approvals, real-time SSE telemetry, and JWT/OIDC RBAC security.

### Medium (LinkedIn Featured / Portfolio Project Overview)
> Designed and engineered **AgentOS**, a full-stack multi-agent AI digital employee platform that converts natural-language objectives and uploaded datasets into structured execution plans and verified deliverables. A five-agent LangGraph state machine (`Planner`, `Research`, `Analysis`, `Executor`, `Verifier`) coordinates allowlisted tools via an official MCP `stdio` server, streams live telemetry over Server-Sent Events (SSE), and pauses at database-persisted Human-in-the-Loop (HITL) checkpoints before consequential deliverables. Built with defense-in-depth security including JWT/OIDC authentication, Admin/Operator/Viewer RBAC, tenant/ownership IDOR protection, SSRF & prompt-injection guards, Redis-backed rate limiting, and Docker/Nginx deployment configs.

---

## 2. Resume Bullet Points
- Architected **AgentOS**, a full-stack multi-agent AI orchestration platform (**FastAPI, LangGraph, Google Gemini, React 18, TypeScript, SQLite/Redis**) implementing conditional 5-agent routing (`Planner → Research → Analysis → Executor → Verifier`) with bounded self-correction and transient API retry recovery.
- Built an official **Model Context Protocol (MCP)** `stdio` tool server and lifecycle-managed client (`agentos-mcp-server`) exposing allowlisted `web_search`, `csv_analyzer`, `chart_generator`, `pdf_report_generator`, and `excel_report_generator` tools with transparent local fallback.
- Engineered deterministic **Pandas & Matplotlib** CSV profiling pipelines exporting **ReportLab PDF** (atomic `KeepTogether` pagination) and **OpenPyXL `.xlsx`** workbooks (live formulas, embedded charts, and formula-injection sanitization).
- Implemented backend-enforced **Human-in-the-Loop (HITL)** approval checkpoints with persistent state recovery, `409 Conflict` replay protection, immutable audit logs, and real-time **SSE** streaming with atomic sticky lifecycle replay.
- Hardened platform security with **PBKDF2-SHA256 + JWT / OIDC (JWKS)** authentication, `Admin`/`Operator`/`Viewer` RBAC, cross-tenant IDOR isolation, upload magic-byte/MIME validation, SSRF IPv4/IPv6 filtering, Redis-backed sliding-window rate limiting, and multi-stage **Docker/Nginx** configs backed by **35 automated pytest tests**.

---

## 3. Technical Interview Questions & Answers

### Q1. Why did you choose LangGraph conditional routing instead of a fixed sequential chain?
**Answer:** Not every task requires web research or CSV analytics. A simple planning memo only needs `Planner → Executor → Verifier`, whereas a dataset task needs `Planner → Analysis → Executor → Verifier`. LangGraph's shared `AgentState` and conditional edges skip unused agents (reducing latency and token usage) while enabling a bounded `Verifier → Executor` revision loop when deterministic artifact checks flag issues.

### Q2. How does MCP integration work in AgentOS, and how did you handle subprocess overhead?
**Answer:** AgentOS exposes its five allowlisted tools via an official `mcp` SDK `FastMCP` server (`mcp_server/server.py`) over `stdio` JSON-RPC. Originally, spawning a fresh Python subprocess per discovery and tool call added ~5s overhead per call. I refactored `MCPClientService` to manage a persistent `ClientSession` inside a dedicated `asyncio` owner task tied to FastAPI's `lifespan` (with config-signature checking, single-retry transport recovery, and one-shot scoped sessions for standalone loops), dropping warm discovery to a few milliseconds while guaranteeing clean process termination on shutdown.

### Q3. How do you prevent an LLM from hallucinating numbers in financial/CSV reports?
**Answer:** LLMs never compute dataset totals. `AnalysisAgent` invokes deterministic Pandas/NumPy code (`csv_analyzer`) to compute exact sums, averages, group-bys, trends, and outliers, then passes `<computed_dataset_metrics>` as read-only structured context to `ExecutorAgent` and `VerifierAgent`. OpenPyXL workbooks embed live `=SUM(...)` Excel formulas directly referencing the raw dataset worksheet.

### Q4. How do you defend against prompt injection and SSRF when researching the web or reading uploads?
**Answer:** Uploaded files pass extension allowlists, MIME checks, binary magic-byte/NUL rejection, and UTF-8/JSON parsing. External web snippets and document excerpts are stripped of control characters, scrubbed of spoofed closing XML tags (`wrap_untrusted_text`), and wrapped inside `<untrusted_input>`, `<untrusted_attachment>`, and `<untrusted_external_sources>`. `web_search` validates every URL through `is_safe_public_url()`, blocking non-HTTP(S) schemes, credentials in URLs, localhost, metadata endpoints, private IPv4 ranges, and IPv4-mapped IPv6 loopback addresses (`::ffff:127.0.0.1`).

### Q5. How does your Human-in-the-Loop (HITL) approval gate prevent replay or bypass?
**Answer:** When a task pauses at `awaiting_approval`, the workflow persists its serialized state and creates an `ApprovalRequest` row in SQLite. Decisions (`POST /api/approvals/{id}/decide` or `/api/tasks/{id}/approve`) execute an atomic `UPDATE approval_requests SET status=... WHERE id=:id AND status='pending'`. If `rowcount == 0` (already approved, rejected, or expired), the backend returns `409 Conflict`. On rejection, Executor is never invoked and zero artifacts are created.

### Q6. Why do you use `HttpOnly` session cookies alongside Bearer JWTs?
**Answer:** Browser native APIs like `EventSource` (used for real-time SSE) and `<a download>` (used for streaming PDF/Excel downloads) cannot attach custom `Authorization: Bearer` headers. Issuing an `HttpOnly`, `SameSite=Lax` cookie on login/register/OIDC exchange allows SSE and file downloads to authenticate securely without exposing tokens to JavaScript (`localStorage`), while still supporting `Authorization: Bearer` for programmatic API clients.

### Q7. How did you fix the PDF chart heading pagination issue?
**Answer:** ReportLab evaluated each chart title `Paragraph` and `RLImage` independently, so a title at the bottom of a page could stay on page N while the 3.45-inch chart wrapped to page N+1. Wrapping each `(title, image, spacer)` group in `KeepTogether([...])` and setting `keepWithNext=True` on section headings guarantees titles and charts always stay on the same page, verified by `test_pdf_chart_heading_never_orphaned_from_chart_image` using `pypdf`.

### Q8. How did you prevent `403` IDOR vulnerabilities across tenants and users?
**Answer:** Every `Task`, `UploadedFile`, `GeneratedReport`, `ApprovalRequest`, and `AuditLog` carries `tenant_id` and `owner_id`. List endpoints filter by `tenant_id == current_user.tenant_id` (and `owner_id == current_user.id` for non-admins), and detail/download/SSE/cancel/delete/approve routes enforce `assert_resource_access()`, rejecting cross-tenant or cross-owner requests with `403 Forbidden` and logging `authz_denied` audit events.

### Q9. How does rate limiting work in local dev vs. Docker production?
**Answer:** `RedisBackedRateLimiter` uses Redis sorted sets (`ZREMRANGEBYSCORE`, `ZCARD`, `ZADD`, `PEXPIRE`) for distributed sliding-window enforcement when `REDIS_URL` is configured, and falls back gracefully to a bounded-memory `SlidingWindowRateLimiter` when `REDIS_URL` is unset or transiently unreachable.

### Q10. What steps are still required before exposing AgentOS on the public internet?
**Answer:** Run `docker compose up -d --build` on a Docker host behind TLS termination (`deploy/nginx-https.conf`), set a strong `AUTH_JWT_SECRET`, restrict `CORS_ORIGINS`, disable self-registration (`AUTH_ALLOW_SELF_REGISTRATION=false`) or wire external OIDC PKCE redirects, and migrate `DATABASE_URL` from SQLite to PostgreSQL if scaling across multiple backend workers.
