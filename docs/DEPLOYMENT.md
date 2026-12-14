# AgentOS Deployment Guide

## 1. Local Windows Development Setup
1. **Python Backend (`.venv`)**:
   ```powershell
   cd backend
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   uvicorn main:app --host 127.0.0.1 --port 8000
   ```
2. **React Frontend**:
   ```powershell
   cd frontend
   npm install   # If PowerShell hits npm.ps1 shim issue, run npm.cmd
   npm run dev
   ```
3. Access `http://127.0.0.1:5173/`, navigate to **Launch Workspace**, and register the first **Administrator** user.

---

## 2. Docker Compose Deployment (Frontend + Backend + Redis)
1. Copy `.env.production.example` to `.env` and configure:
   - `GEMINI_API_KEY=<your-key>`
   - `AUTH_JWT_SECRET=<48+ char random secret>`
   - `CORS_ORIGINS=https://your-domain.example` (or `http://localhost:8080` for local Docker testing with `AUTH_COOKIE_SECURE=false`)
2. Start the stack:
   ```bash
   docker compose up -d --build
   docker compose ps
   ```
3. Persistent Docker volumes:
   - `agentos_data` (`/app/data` — SQLite DB & WAL)
   - `agentos_uploads` (`/app/uploads` — validated uploads)
   - `agentos_outputs` (`/app/outputs` — generated PDFs, `.xlsx` workbooks, and PNG charts)
   - `agentos_redis` (`/data` — Redis AOF store for rate limiting)

---

## 3. HTTPS Reverse Proxy (Public Production)
Before exposing AgentOS publicly:
1. Terminate TLS 1.2/1.3 using [deploy/nginx-https.conf](../deploy/nginx-https.conf) (with Let's Encrypt or managed certificates).
2. Keep `proxy_buffering off;` and `proxy_read_timeout 3600s;` for `/api/` so real-time SSE streams do not stall.
3. Set `APP_ENV=production`, `AUTH_COOKIE_SECURE=true`, and `AUTH_ALLOW_SELF_REGISTRATION=false` (or configure OIDC JWKS).
4. Always back up `backend/data/agentos.db` before schema upgrades using SQLite's online backup API.

---

## 4. Render Free Web Service + Neon PostgreSQL (Zero-Cost Unified Deployment)

AgentOS includes a unified root [Dockerfile](../Dockerfile), [render.yaml](../render.yaml), and [.env.render.example](../.env.render.example) that serve both the built React SPA and FastAPI backend under a single HTTPS origin (`HttpOnly; SameSite=Lax` cookies and same-origin SSE streaming work natively).

1. **Provision Neon PostgreSQL (Free Tier):**
   - Create a project on Neon (`1 GB` free storage) and copy the pooled `postgresql://...?sslmode=require` connection string (`backend/database/session.py` automatically normalizes `postgres://`/`postgresql://` to `postgresql+psycopg://` with `pool_pre_ping=True`).
2. **Create Render Web Service (Docker, `Free` Plan):**
   - Connect the public repository using `render.yaml` or root `Dockerfile`. Render automatically injects `$PORT`.
3. **Set Required Environment Secrets in Render Dashboard (never commit real values):**
   - `DATABASE_URL=<Neon connection string>`
   - `CORS_ORIGINS=https://<your-service>.onrender.com`
   - `AUTH_JWT_SECRET=<48+ char random secret>`
   - `DEPLOYMENT_PROFILE=render_free` (enforces `effective_mcp_enabled=false` to stay comfortably within Render's `512 MB` RAM limit while keeping full MCP `stdio` enabled locally)
   - `DEMO_MODE=true` (safe deterministic portfolio execution with zero Gemini API spend; or set `DEMO_MODE=false` + `GEMINI_API_KEY` + `LIVE_AI_ADMIN_ONLY=true` + `MAX_LIVE_TASKS_PER_DAY=15` to allow Admin-only live AI PDF reports while keeping `recruiter-demo` strictly read-only)
   - `AUTH_ALLOW_SELF_REGISTRATION=false`, `TRUST_PROXY_HEADERS=true`, `AUTH_COOKIE_SECURE=true`
   - `DEMO_VIEWER_ENABLED=true`, `DEMO_VIEWER_EMAIL=recruiter-demo@agentos.local`, `DEMO_VIEWER_PASSWORD=<strong demo password>`
   - `ADMIN_BOOTSTRAP_EMAIL` & `ADMIN_BOOTSTRAP_PASSWORD` (pre-seeds the private Admin account so unauthenticated visitors cannot register as first Admin)
4. **Free-Tier Operational Caveats:**
   - **Sleep & Cold Starts:** Render Free spins down after `15` minutes of inactivity (`30–50s` cold wake); `/api/health` serves as the health check, and SSE streams emit `15s` keepalives (`: keepalive` + `ping`).
   - **Ephemeral Container Disk:** Render restarts clear `/app/backend/outputs`, while startup seeding automatically regenerates the isolated `recruiter-demo` PDF, Excel `.xlsx`, and Matplotlib chart files.
