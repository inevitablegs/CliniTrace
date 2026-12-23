# CliniTrace clinician UI

Next.js (App Router) + TypeScript + Tailwind CSS. Built as a static export and served by the FastAPI backend, so the demo runs as one process.

All data shown is SYNTHETIC. The UI is decision support only: a qualified clinician must review every output.

## Build and serve with the backend (demo mode)

```powershell
cd frontend
npm install
npm run build          # writes frontend/out
cd ..
.venv\Scripts\python -m uvicorn clinitrace.api:app --port 8000
```

Open http://localhost:8000/. FastAPI mounts `frontend/out` only if it exists at startup, so restart uvicorn after a rebuild.

## Develop with hot reload

Run the backend on :8000 (command above), then:

```powershell
cd frontend
$env:NEXT_PUBLIC_API_BASE = "http://localhost:8000"
npm run dev
```

Open http://localhost:3000/. The backend's CORS settings allow localhost:3000.

`NEXT_PUBLIC_API_BASE` is read at build time. Leave it unset for `npm run build`, so the built UI calls the API on its own origin.

## Pages

| URL | What it shows | Permission |
| --- | --- | --- |
| `/` | Demo user picker, then the patient list | `patient:read` |
| `/patient?id=P002` | Patient workspace: Summary, Handover (SBAR), Timeline, Q&A, Alerts, Sources, Facts & review, with the source viewer on the right (a drawer on narrow screens). `&tab=qa` opens a tab directly. | `patient:read`, plus `summary:read`, `summary:llm` and `qa:ask` for those features |
| `/eval` | Evaluation report: KPI tiles, extraction table, assumptions and limitations, all metrics | `eval:read` |
| `/audit` | Hash-chained audit log | `audit:read` |

Static export means there are no dynamic route segments: the patient is a query parameter.

## Sign-in (prototype)

Choose a demo user (`dr.mehta` doctor, `nurse.asha` nurse, `qa.admin` admin). The choice is kept in localStorage and sent as the `X-User` header. `/api/me` returns the role's permissions, and the UI hides or disables what the role cannot use. The backend enforces the same permissions, returning 403.

## Code map

- `lib/api.ts`: typed API client (`X-User` header, friendly error messages). `lib/types.ts`: response types.
- `lib/session.tsx`: demo user, permissions, health and disclaimer.
- `lib/source.tsx`: click-to-source state. It caches documents per patient, and every chip click calls `/evidence/{id}` so the view is audited.
- `components/SourceViewer.tsx`: full document text with every evidence span clickable, the cited span highlighted and scrolled into view, and the facts extracted from it.
- `components/Claims.tsx`: claim rows, evidence chips, verified badge, coverage bar and the held-for-review drawer.
- `components/tabs/*`: one file per workspace tab.
