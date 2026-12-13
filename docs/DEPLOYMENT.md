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
1. Terminate TLS 1.2/1.3 using [deploy/nginx-https.conf](file:///d:/downloads/AgentOS/deploy/nginx-https.conf) (with Let's Encrypt or managed certificates).
2. Keep `proxy_buffering off;` and `proxy_read_timeout 3600s;` for `/api/` so real-time SSE streams do not stall.
3. Set `APP_ENV=production`, `AUTH_COOKIE_SECURE=true`, and `AUTH_ALLOW_SELF_REGISTRATION=false` (or configure OIDC JWKS).
4. Always back up `backend/data/agentos.db` before schema upgrades using SQLite's online backup API.
