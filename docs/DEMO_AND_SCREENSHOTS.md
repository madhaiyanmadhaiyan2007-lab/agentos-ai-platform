# AgentOS — Live Demonstration Checklist & Screenshot Capture Guide

## 1. Pre-Demo Verification Checklist
1. Confirm `.env` exists locally with `GEMINI_API_KEY`, `DEMO_MODE=false`, `MCP_ENABLED=true` (never open `.env` on screen during a live demo or recording!).
2. Start backend (`uvicorn main:app --host 127.0.0.1 --port 8000`) and frontend (`npm run dev` on `http://127.0.0.1:5173/`).
3. Verify `/api/health` shows `API Online (Live · gemini-3.5-flash-lite)` and header badge shows `MCP Connected (5)`.
4. Sign in with an `ADMIN` or `OPERATOR` account on `/dashboard`.

---

## 2. 5-Minute Live Demonstration Script
1. **Landing Showcase (`/`):** Show the dark glassmorphism UI, 3D robot mascot, 5-agent architecture cards, and workflow steps.
2. **Mission Control (`/dashboard`):** Highlight real SQLite-backed metrics, active execution feed, and recent deliverables.
3. **MCP & Tool Governance (`/agents`):** Click **Run MCP Discovery** to show live `stdio` tool discovery (`web_search`, `csv_analyzer`, `chart_generator`, `pdf_report_generator`, `excel_report_generator`) with risk classifications and execution latency.
4. **CSV Analysis + Verified PDF/Excel (`/new-task` → `/workflow` → `/reports`):**
   - Attach `backend/tests/fixtures/sample_sales.csv`, turn Human Approval **OFF**, and run `"Analyze sample_sales.csv revenue totals and generate PDF and Excel reports."`
   - Show real-time SSE transitions on `/workflow` (`Planner → Analysis → Executor → Verifier`), then download and open both the generated PDF and `.xlsx` workbook from `/reports`.
5. **Human-in-the-Loop Approval & Rejection (`/new-task` → `/approvals`):**
   - Enable Human Approval **ON** and submit a report task. Show it pausing in `awaiting_approval` with the modal and pending badge.
   - Approve to show seamless resumption, then run a second task and **Reject** it to demonstrate cancellation with zero generated artifacts and full `AuditLog` tracking.
6. **RBAC & Security (`/settings`):** Show `Identity, Role & Tenant Isolation` and `Tenant Role Management` (`Admin` / `Operator` / `Viewer`).

---

## 3. Screenshot Capture Guide (`assets/screenshots/`)
Clean, non-sensitive screenshots are stored in `assets/screenshots/` using `1440x900` desktop viewport framing:

| Filename | Route / Source | What Is Captured |
| :--- | :--- | :--- |
| `01-landing-page.png` | `/` | Hero section, 3D robot mascot, and `API: Live` header badge |
| `02-login-page.png` | `/dashboard` (signed out) | `AuthGateCard` showing JWT/OIDC protection |
| `03-mission-control-dashboard.png` | `/dashboard` | KPI cards, live agent status panel, workflow, and output preview |
| `04-ai-agents-mcp-tools.png` | `/agents` | `CONNECTED · STDIO` MCP banner and 5 tool registry cards |
| `05-live-execution-workflow.png` | `/workflow` | Interactive React Flow graph after live CSV execution |
| `06-human-approval-center.png` | `/approvals` | Pending approval queue, decision history, and redacted audit trail |
| `07-csv-analysis-visualizations.png` | `/workflow` (lower cards) | Deterministic Pandas dataset summary and Recharts visualizations |
| `08-execution-history.png` | `/history` | Persistent SQLite execution table with Live/Demo badges |
| `09-analytics-dashboard.png` | `/analytics` | Real DB execution charts and category breakdown |
| `10-reports-downloads.png` | `/reports` | Verified PDF & Excel deliverable cards with download actions |
| `11-generated-pdf-report.png` | `/api/reports/{id}/download` (Chrome PDF) | Multi-page ReportLab deliverable (`rpt_292753e33d8e.pdf`) rendered in Chrome |
| `12-generated-excel-workbook.png` | `/reports` (XLSX Preview modal) | In-app workbook summary preview (`rpt_38a841d827d6.xlsx`) |

> **Manual Spreadsheet Capture Note:** Chrome does not render `.xlsx` binaries natively, so `12-generated-excel-workbook.png` captures the verified in-app workbook preview modal. If you want a spreadsheet grid capture for slide decks, download an `.xlsx` deliverable from `/reports`, open it locally in Microsoft Excel or LibreOffice Calc (`Executive Summary`, `Raw Data`, `Regional & Category`, `Insights & Recs`), verify no private data appears, and replace/add the desktop capture cleanly.
>
> **Privacy Reminder:** Never capture `.env`, terminal logs containing environment dumps, API keys, passwords, or private user emails/data in screenshots (mask/redact before committing).
