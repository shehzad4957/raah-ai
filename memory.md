# Development Memory

## Current state (2026-12-12)
- **Next-generation programme started** (D-040): Gate 1 audit done — `docs/ARCHITECTURE_AUDIT.md` (findings F-1..F-12),
  `docs/IMPLEMENTATION_ROADMAP.md` (gates 2a..7), decisions D-040..D-043. Baseline 2026-12-12: Python 518 passed, .NET 150 passed.
- 2026-12-12 Gate 2a done (approved): Education Context Layer `ai-service/education-context/` + `app/context/` (D-043 Accepted);
  enum_text, geography, relevance filter, WorkflowLimits, DEFAULT_FRESHNESS read from it. pytest 537 passed; eligibility eval
  63 cases 0 false-eligible. GB districts file is `draft`. Docker not installed locally (image build not tested).
- 2026-12-12 Gate 2b done (approved, D-044): `Display.IntakeStatus` (Upcoming/Open/Closed/Unknown at viewing time) + card badge,
  upcoming deadline says "Opens …"; freshness only in policies.yaml, .NET `CachedRecordsLookback` 90 days. pytest 538, .NET 167.
  New finding F-13: NU1903 advisories on Microsoft.Extensions.Validation 10.0.15 / Microsoft.Bcl.Cryptography 10.0.2 (Gate 5c).
- 2026-12-12 Gate 2c done (approved, D-045): `CycleFacts` + `CycleRevisions` table, evidence `VerifiedAt`/`PromptVersion`,
  record `extractionPromptVersion`; migration `CycleRevisionsAndEvidenceProvenance` applied to `RaahAi` (verified, data unchanged).
  pytest 539, .NET 176. Doc: docs/EVIDENCE_PROVENANCE.md. Not built: revision review API/screen (roadmap 2c-r).
- 2026-12-12 Gate 2d done (approved, D-046): cached records = newest reading per recent cycle (chosen via EligibilityEvaluations,
  not Rejected, max 50), content from that run's record. .NET 179, pytest 539. Phase 2 (context and knowledge) complete.
  Next: Phase 3 — 3a run cancellation (public API + enum, approval) / 3b workflow docs. D-042 (lease worker) still Proposed.

## Earlier state (2026-11-23)
- Plan: Agentic Navigator brief (docs/ROADMAP.md). Stack unchanged; SQL Server kept (D-002).
- Last completed: **Phase 10 — Frontend**; **Phase 11 in progress** — evaluation dataset v1 (draft labels, needs human review) and harness
  `app/evaluation/` done; eligibility 56/56, 0 false-eligible. Live runs now go through Vertex AI (D-032), each one approved first.
- Client: `src/Raah.Client` (Pages: Home, Login, Register, Start, Run, Results, Runs; Components; Services; State; ViewModels; css tokens).
- Planning: `app/agents/planning.py`, prompt `prompts/planning.v1.md`.
- Orchestration: `app/workflow/runner.py` (state machine), `app/agents/orchestrator.py` (ADK BaseAgent + InMemoryRunner),
  `app/api/runs.py` (NDJSON), `app/agents/profile_parser.py` (prompt `profile.v1`). .NET: `ProfileController`, `RunsController`,
  `Application/Runs/RunService`, `Infrastructure/Runs/*` (queue, worker, processor, result writer).
- `RaahAi` is at migration `NavigatorRuns` (applied 2026-11-23). When Visual Studio runs the API, `bin/` is locked: use
  `dotnet ef database update --no-build ...` and `dotnet test --artifacts-path <scratch>`; never stop the user's VS session.
- Eligibility: `app/eligibility/engine.py`, `geography.py`, `app/agents/eligibility.py`. Extraction prompt now `extraction.v2`.
- Verification: `app/verification/evidence.py`, `checks.py`, `app/agents/verification.py`. Open: D-020 (.NET OpportunityType nullable).
- Swagger: Swashbuckle 11.0.1 at /swagger (Development only). Built-in Microsoft.AspNetCore.OpenApi removed (version conflict).
- Extraction: `app/agents/extraction.py`, `app/llm/structured.py`, `app/tools/pdf_text.py`, `ocr.py`, prompt `prompts/extraction.v1.md`.
- Discovery: `app/tools/safe_fetch.py`, `html_text.py`, `app/agents/discovery.py`, `search.py`, `app/workflow/events.py`. Live no-LLM run works.
- Python contracts in `ai-service/app/schemas/`, tool catalogue `app/tools/registry.py`, allowlist `app/sources/official_sources.json`.
- Git initialised on `main`, no commits.

## What exists
- .NET 10 `Raah.slnx`: Domain = navigator model (D-014) + identity; Contracts = response wrappers + auth DTOs; Application = AuthService,
  auth abstractions, exceptions; Infrastructure = EF (RaahDbContext, configs, timestamp interceptor, repositories, unit of work),
  PBKDF2 hasher, JWT service, AI client; Api = AuthController, JWT bearer + rate limiter, exception handler, health, SPA hosting.
- AI service: FastAPI skeleton (service key, JSON logs, body limit, `/health`, `/v1/info`). Pinned: google-adk 2.15.0, google-genai 2.34.0,
  pymupdf 1.28.2, beautifulsoup4 4.15.0, httpx 0.28.1. No agents yet.
- User-secrets (Raah.Api): `AiService:ApiKey`, `Jwt:SigningKey`. `ai-service/.env` holds the same service key.

## Database
- `RaahAi` (dev): migration `20261123134312_InitialSchema` applied (22 tables incl. history). No user data.
- `RaahAi_Dev`: legacy Phase-1 schema, untouched pending user approval to drop.
- `RaahAi_Test`: reset per integration-test run (name-guarded).

## Findings
- HEC reachable; robots.txt 404; homepage → `/english/Pages/default.aspx` (SharePoint).
- `gbeef.org.pk` NXDOMAIN (local + 8.8.8.8) — official GBEEF domain unknown.
- DOEC GB `www.doecgb.gov.pk` (user-supplied): robots allows all; criteria/seats/courses pages per nomination category; no scholarship
  forms open at 2026-11-23. Allowlist = HEC + DOEC GB (D-015).
- 2026-11-24: 20 universities added (D-021), crawled only when the student targets them. COMSATS readable via the Lahore campus
  site and ww2 scholarships office (main site 403s bots). COMSATS Lahore Spring 2027: BS CS listed, last date 4 Jan 2027.
- 2026-11-24: migration `20261124083420_ProfileTargetInstitution` applied to `RaahAi` (verified: column present, 1 profile kept).
  Runs now stop for a missing degree or a level/result mismatch (D-022).
- 2026-11-24: relevance filter (D-023) before extraction and before eligibility. Type/level word mapping + cache reuse rule (D-024).
- 2026-11-24 live evaluation (COMSATS BS CS, Intermediate 70.45%, GB). Run 1: 0 results (6/6 extractions HTTP 429). Run 2: daily
  quota (20/day on gemini-2.5-flash) hit, extraction timeout. Run 3 (gemini-3.5-flash, paced): 5 results — COMSATS Lahore
  Admissions Spring 2027 (closes 2027-01-04), NEST, Abdullah Foundation (COMSATS), DOEC BS General Seats, Kuwait (closed);
  Commonwealth Master's/PhD and DOEC MBBS/DVM/engineering filtered out. Fixes: D-025 (quota), D-026 (university), D-027 (UI).
- 2026-11-24: sources by field (D-028): 42 sources (39 universities, UHS admission body, HEC, DOEC GB); with no named
  university the top 4 for the student's field are read.
- Tests 2026-11-24: Python 424; .NET 150 (Domain 13, Application 20, Client 49, API integration 68).
- 2026-11-26: Google Cloud project `starry-diode-414116` on the Buildathon billing account; APIs enabled; $2 budget alert
  (docs/CLOUD_USAGE.md). Gate 3a: Gemini moved to Vertex AI + ADC, no API key (D-032); location `global`; old key removed from
  `.env`; the user is revoking it. Gate 3b: one connectivity call succeeded (7 in / 1 out / 98 thinking tokens, ~$0.0009).
  Gate 3c-prep: cost controls (D-039) — per-operation thinking levels, usage ledger incl. OCR/search/thinking, $0.75 run cap,
  truncation handling; retries moved from the SDK into `attempt_call`. Python tests 503 passed. Duplicate decisions D-021..D-026
  (2026-11-23 set) renumbered D-033..D-038. Initial commit 4b33645.
- 2026-11-26: prices confirmed via search results of the pricing page ($1.50 in / $9.00 out, global); user's live-page check pending. Hard evaluation page fetched (FAST-NUCES eligibility,
  no AI) and labelled as DRAFT `evaluation/datasets/v1/drafts/nu-bs-computing.json` — awaiting user review. Added: AND/OR grouping
  score, `sectionHeadings` filter, `--suite extraction-ab` with a shared $0.60 total cap. Python tests 518 passed.
  Next: user reviews the labels -> merge the case -> Gate 3c-a (12 calls). PROFILE_1/2 and Cloud Run not approved.
- 2026-11-26 DEPLOYED (user-approved, demo day 24 h): https://raah-web-140416044456.us-central1.run.app — Cloud SQL (private IP),
  raah-ai internal, secrets in Secret Manager; health/ready and auth verified. Resources: docs/CLOUD_USAGE.md. Teardown after the day
  needs the user's approval. Labels approved + case merged; extraction MEDIUM; Gate 3c-a deferred (deployment first).
  App address now https://shadraah-140416044456.us-central1.run.app (Cloud Run `shadraah`, web v3; Firebase declined, APIs disabled).
  raah-web v2: WASM fingerprinting off (hosted publish left an unreplaced fingerprint placeholder -> 404 -> app stuck loading).
- 2026-11-26 OFFLINE (user request): Cloud Run services deleted, Cloud SQL stopped (data kept). Redeploy on request with
  `deploy/redeploy.ps1` (saved configs in `deploy/services/`); offline again with `deploy/undeploy.ps1`. See docs/CLOUD_USAGE.md.
- Open: Phase 12 deployment (Cloud Run, service account with roles/aiplatform.user). Evaluation accounts `eval-*@example.com` / `ui-*@example.com` exist in `RaahAi` (dev data, safe to delete on request).

## Known issues
- Starlette TestClient deprecation warning (httpx) in pytest — harmless.
- Eligible can rest on few extracted conditions (D-026 note); Kuwait language-course scholarship (closed) passes the relevance
  filter because it names no field or study level.
- Fixed 2026-11-24: pytest read the real `ai-service/.env`; `tests/conftest.py` now ignores it (4 tests failed once LLM_MODEL was set).

## Running in Visual Studio
- Single startup project: **Raah.Api** (it serves the API and the Blazor client on the same origin). Since 2026-11-24 the client
  may also run on its own at http://localhost:5000 (D-012 amendment: `ApiBaseUrl` + `Cors:AllowedOrigins`).
- Profiles: `https` opens Swagger; `https (open app)` opens the app at https://localhost:7273. Start the AI service separately.
## Run commands
```
dotnet build Raah.slnx ; dotnet test Raah.slnx
dotnet run --project src/Raah.Api --launch-profile http      # http://localhost:5118, Swagger UI at /swagger (Development)
cd ai-service ; .\.venv\Scripts\python -m uvicorn app.main:create_app --factory --port 8000
cd ai-service ; .\.venv\Scripts\python -m pytest
```
