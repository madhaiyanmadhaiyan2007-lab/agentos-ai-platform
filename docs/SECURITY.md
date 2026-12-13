# AgentOS Security Hardening & Pre-Deployment Authorization Guide

## Current Security Posture (Local / Single-Operator Workspace)

AgentOS is hardened for local and controlled development operation:
- **Backend-Only Secrets**: `GEMINI_API_KEY`, `TAVILY_API_KEY`, and `SERPER_API_KEY` are loaded exclusively by the FastAPI backend (`backend/config.py`) and never returned in `/api/health`, `/api/agents`, SSE streams, logs, or frontend builds.
- **Secret Redaction**: `backend/services/security.py` and `SecretRedactingFilter` in `backend/services/logging_config.py` scrub API keys and bearer/key-shaped tokens from logs and sanitized error responses.
- **HTTP Hardening**:
  - `SecurityHeadersMiddleware` sets `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, and `Permissions-Policy`.
  - `RequestSizeLimitMiddleware` enforces `MAX_JSON_BODY_BYTES` (1 MB default) and bounded multipart upload limits (`MAX_UPLOAD_SIZE_MB`).
  - `RateLimitMiddleware` provides configurable sliding-window rate limiting (`RATE_LIMIT_ENABLED`, `RATE_LIMIT_REQUESTS_PER_MINUTE`, `RATE_LIMIT_WRITE_REQUESTS_PER_MINUTE`) returning `429 Too Many Requests` with `Retry-After`.
  - `CORSMiddleware` disallows wildcard `*` origins when credentials are enabled and restricts allowed HTTP headers.
- **Upload & Download Safety**:
  - Extension allowlist (`.csv,.txt,.md,.json`), content-type validation, binary magic-byte and NUL-byte rejection, UTF-8 verification, JSON syntax validation, and UUID-renamed storage.
  - `resolve_safe_path()` blocks `..`, `/`, `\`, `:`, and `\x00` traversal/stream tricks.
  - Report downloads restrict extensions to `.pdf`, `.xlsx`, `.md` with `X-Content-Type-Options: nosniff`, and Excel cells neutralize leading formula characters (`=`, `+`, `-`, `@`, `\t`, `\r`, including whitespace-prefixed formulas).
- **AI Agent & MCP Governance**:
  - Untrusted user inputs, uploaded document excerpts, and web snippets are stripped of control characters and delimiter-escaped (`wrap_untrusted_text`).
  - `web_search` blocks SSRF targets (`localhost`, `.local`, `.internal`, private/link-local/loopback/IPv4-mapped IPv6 ranges, and URL credentials).
  - `MCPClientService` enforces `MCP_ALLOWED_SERVERS` and the `ToolRegistry` allowlist before any MCP stdio RPC.
  - High-risk tools and HITL checkpoints require backend-persisted `ApprovalRequest` authorization with atomic `UPDATE ... WHERE status='pending'` replay/duplicate protection.

---

## Mandatory Authentication & Authorization Requirements Before Public Deployment

AgentOS currently operates **without user authentication** (intended for single-operator localhost use). Before exposing AgentOS on a shared network or public internet, implement all of the following:

1. **User Authentication (OIDC / OAuth2 / JWT)**:
   - Require authenticated sessions or bearer JWTs (short-lived access tokens + HttpOnly/Secure/SameSite refresh cookies) on every `/api/*` endpoint except `/api/health`.
   - Enforce TLS termination (`HTTPS` only) with `Strict-Transport-Security` (HSTS).
2. **Role-Based Access Control (RBAC)**:
   - Separate roles such as `viewer` (read tasks/reports), `operator` (create tasks, upload files, cancel runs), and `approver`/`admin` (decide HITL approvals, trigger MCP discovery, manage uploads).
   - Bind `ApprovalDecisionRequest.decided_by` to the verified authenticated user identity from the token/session rather than accepting client-supplied strings.
3. **Tenant / Resource Ownership Isolation**:
   - Associate `tasks`, `uploaded_files`, `generated_reports`, `approval_requests`, and `audit_logs` with `owner_id` / `tenant_id` and filter every query and `/api/reports/{id}/download` / `/api/tasks/{id}/events` check by authorized owner or role.
4. **Distributed Rate Limiting & WAF**:
   - Replace the single-process in-memory `SlidingWindowRateLimiter` with a Redis-backed limiter if running multiple Uvicorn workers, and place behind a reverse proxy/WAF.
5. **Production Environment Checklist**:
   - Set `APP_ENV=production`, restrict `CORS_ORIGINS` strictly to the production frontend origin(s), store secrets in a vault/secret manager, and enable centralized immutable audit log shipping.
