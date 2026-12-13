# AgentOS REST & SSE API Reference

All protected endpoints accept either an `Authorization: Bearer <jwt>` header or the `HttpOnly` session cookie (`agentos_session`) issued on login/registration.

## Public Endpoints
- `GET /` — Service metadata.
- `GET /api/health` — Database, execution mode (`demo` / `live`), Gemini model name (never exposes keys), LangGraph, and MCP status.
- `GET /api/auth/status` — Returns `{ auth_required, has_users, allow_self_registration, oidc_enabled, oidc_issuer, oidc_client_id }`.
- `POST /api/auth/register` — Registers initial `admin` (when `users` is empty) or `operator` account; returns JWT + sets `HttpOnly` cookie.
- `POST /api/auth/login` — Authenticates email/password; returns JWT + sets `HttpOnly` cookie.
- `POST /api/auth/oidc/token` — Verifies an OIDC JWT via configured JWKS (`RS256`/`ES256`) and issues an AgentOS session.

## Authenticated Session & RBAC (`Admin` / `Operator` / `Viewer`)
- `POST /api/auth/logout` — Revokes active JWT `jti` and clears cookie.
- `GET /api/auth/me` — Returns current user profile, role, and `tenant_id`.
- `GET /api/auth/users` (**Admin**) — Lists users within the administrator's tenant.
- `PATCH /api/auth/users/{user_id}/role` (**Admin**) — Updates user `role` (`admin` | `operator` | `viewer`) and `is_active`.

## Tasks & Real-Time SSE
- `POST /api/tasks` (**Admin, Operator**) — Creates a task owned by `current_user` and launches LangGraph/Demo execution. Validates `upload_id` ownership.
- `GET /api/tasks` (**All authenticated**) — Lists tasks scoped to `tenant_id` (and `owner_id` for non-admins).
- `GET /api/tasks/{task_id}` (**Owner or Admin**) — Full task telemetry, agent states, logs, tool executions, approvals, and reports.
- `GET /api/tasks/{task_id}/events` (**Owner or Admin**) — `text/event-stream` SSE stream emitting `snapshot`, sticky `tool_discovered`, `agent_status`, `progress`, `log`, `tool_*`, `approval_requested`, `workflow_*`, and terminal events.
- `POST /api/tasks/{task_id}/approve` (**Owner or Admin**) — Approves or rejects a paused HITL checkpoint (`409` on replay/non-pending).
- `POST /api/tasks/{task_id}/resume-verification` (**Owner or Admin**) — Resumes Verifier stage on preserved draft after transient failure.
- `POST /api/tasks/{task_id}/cancel` (**Owner or Admin**) — Cancels a running or paused task cleanly.

## Uploads, Reports & Analytics
- `POST /api/uploads` (**Admin, Operator**) — Validates extension, MIME, UTF-8/JSON syntax, magic bytes, and size (`MAX_UPLOAD_SIZE_MB`).
- `GET /api/uploads` (**All authenticated**) — Lists scoped uploads.
- `DELETE /api/uploads/{upload_id}` (**Owner or Admin**) — Deletes upload metadata and file on disk.
- `GET /api/reports` (**All authenticated**) — Lists scoped report artifacts.
- `GET /api/reports/{report_id}/download` (**Owner or Admin**) — Streams PDF/XLSX/MD with `X-Content-Type-Options: nosniff` and `Cache-Control: private, no-store`.
- `GET /api/reports/charts/{file_name}` (**All authenticated**) — Serves generated Matplotlib PNG charts safely.
- `GET /api/analytics` (**All authenticated**) — Real SQLite-backed task metrics scoped to tenant/owner.

## Agents, Tools, MCP, Governance & Settings
- `GET /api/agents` (**All authenticated**) — 5 specialized LangGraph agent definitions and mode.
- `GET /api/tools` (**All authenticated**) — Allowlisted tool registry, schemas, risk levels, MCP status, and runtime stats.
- `GET /api/mcp/status` (**All authenticated**) — MCP stdio connection status and discovered tools.
- `POST /api/mcp/discover` (**Admin, Operator**) — Triggers MCP stdio discovery and logs an audit entry.
- `GET /api/tools/history` (**All authenticated, scoped**) — Tool execution audit records.
- `GET /api/approvals` (**All authenticated, scoped**) — Pending & historical HITL approval requests.
- `POST /api/approvals/{approval_id}/decide` (**Owner or Admin**) — Atomic single-decision approval/rejection (`409` on duplicate/expired).
- `GET /api/audit-logs` (**Admin, Operator — scoped**) — Persistent governance audit trail (`403` for `Viewer`).
- `GET /api/settings` (**All authenticated**) — Lists non-secret persisted settings.
- `PATCH /api/settings/{key}` (**Admin**) — Updates editable policy settings (`human_approval_required`, `execution_mode`).
