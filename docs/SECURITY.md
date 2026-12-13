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

## Implemented Authentication, Authorization & Rate Limiting (Phase 8+)

AgentOS enforces backend authentication, RBAC, and tenant/ownership isolation across protected `/api/*` endpoints (see [backend/services/auth.py](../backend/services/auth.py) and [docs/API.md](API.md)):

1. **Authentication (`PBKDF2-SHA256` + JWT + OIDC JWKS):**
   - Passwords are hashed with `PBKDF2-HMAC-SHA256` (`310,000` iterations, per-user 16-byte random salt, constant-time comparison).
   - Sessions issue signed `HS256` JWTs with unique `jti` claims delivered as both `HttpOnly`, `SameSite=Lax` cookies (`agentos_session`) and Bearer tokens (`POST /api/auth/logout` revokes active JTIs in SQLite).
   - When `APP_ENV=production`, `get_jwt_secret()` enforces an explicit `AUTH_JWT_SECRET` (48+ chars recommended).
   - Optional OIDC token exchange (`POST /api/auth/oidc/token`) verifies external identity tokens via JWKS, restricting algorithms to `RS256`/`RS384`/`RS512`/`ES256`/`ES384` and validating `iss`, `aud`, `exp`, and `sub`.
2. **Role-Based Access Control (RBAC) & IDOR Isolation:**
   - Distinct roles (`admin`, `operator`, `viewer`) enforced on backend FastAPI dependencies (`get_current_user`, `require_roles`).
   - Tasks, uploads, reports, approvals, and audit logs store `tenant_id` and `owner_id`; detail, SSE, cancel, delete, approval, and report download routes enforce `assert_resource_access()`, returning `403 Forbidden` and logging `authz_denied` on unauthorized access.
   - `ApprovalDecisionRequest.decided_by` is bound on the backend to the authenticated principal identity rather than trusting client-supplied identity strings.
3. **Distributed Rate Limiting with Graceful Fallback:**
   - `RedisBackedRateLimiter` ([backend/services/security.py](../backend/services/security.py)) uses Redis sorted-set sliding windows (`ZREMRANGEBYSCORE`, `ZCARD`, `ZADD`, `PEXPIRE`) when `REDIS_URL` is configured and reachable, and falls back automatically to the bounded in-memory `SlidingWindowRateLimiter` when `REDIS_URL` is blank, unreachable, or the optional `redis` client package is absent locally.

---

## Pending Production Deployment Requirements (Before Public Exposure)

Before exposing AgentOS on a public domain or shared multi-worker infrastructure, complete these operational steps:

1. **Docker & Live TLS Reverse Proxy Verification:** Run `docker compose up -d --build` on a Docker/Linux host (Docker Engine is not installed on the local development workstation), terminate TLS 1.2/1.3 using [deploy/nginx-https.conf](../deploy/nginx-https.conf) with HSTS and `proxy_buffering off` for SSE, and set `AUTH_COOKIE_SECURE=true`.
2. **Production Secrets & Registration Policy:** Configure `APP_ENV=production`, a strong `AUTH_JWT_SECRET`, strict `CORS_ORIGINS`, secret-manager storage for `GEMINI_API_KEY` / API keys, and keep `AUTH_ALLOW_SELF_REGISTRATION=false` (as templated in [.env.production.example](../.env.production.example)).
3. **External OIDC Interactive Login Redirects:** If enabling external SSO in browsers, wire the frontend SPA login flow to redirect to your IdP's authorization/PKCE endpoint before exchanging tokens at `POST /api/auth/oidc/token`.
4. **Multi-Replica Database Scaling:** Local deployments use single-node SQLite WAL; horizontal scaling across multiple backend replicas requires migrating `DATABASE_URL` to PostgreSQL and enabling Redis (`REDIS_URL`).
