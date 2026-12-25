# Day 7 verification

- API methods, paths, role permissions and request payloads matched against saved Day 6 integration sources.
- Vite production build successful.
- Vite preview proxy tested against a local HTTP fixture: /api/auth/me rewrites to /auth/me; Authorization header forwarded intact.
- Chromium browser contract tests (deterministic mocked HTTP, isolated launches in the restricted execution workspace):
  1. Engineer login, create incident, ingest log, evidence search, investigation citation, engineer approval restriction, admin approval.
  2. Viewer write controls absent; second-organization incident list empty and direct incident URL denied.
  3. Evidence service unavailable displayed as error, not an empty response.
  4. Wrong login shown as 401; JWT not persisted to localStorage; reload signs out.
  5. Insufficient-evidence report shown without a fabricated hypothesis; admin rejection; remediation flag false.
- Python live verification script syntax checked.
- Live PostgreSQL, Redis, LLM, MCP and real admin decisions **not run in this isolated workspace**. Run scripts/verify_day7_live.py and the actual UI replay on your own running backend before deployment.
- This is a local release candidate. Vite reports a non-blocking large bundle warning (frontend includes Recharts). Production reverse proxy, containerization and cloud deployment are Day 8 work.
