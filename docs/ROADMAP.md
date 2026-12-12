# Roadmap

Plan replaced on 2026-11-23 by the **Agentic Education Opportunity Navigator** brief. Stack unchanged (SQL Server kept).

Next-generation programme (2026-12-12 onward): see `docs/IMPLEMENTATION_ROADMAP.md`. This file keeps the MVP phase history.

## MVP
A student submits a profile (form or natural language) → orchestrator runs Discovery → Extraction → Verification → Eligibility → Planning
over a small set of official sources (HEC and DOEC GB first; GBEEF replaced by DOEC GB because its official domain could not be
found, D-015; university sources added later, D-021/D-028) → results with classification, evidence, deadlines, documents, official
links; agent execution visible live from real backend events.

Built (originally deferred): user accounts with custom JWT login (D-010).
Deferred: international sources, vector search, notifications, Urdu UI.

## Phases
| # | Phase | Status |
|---|---|---|
| 1 | Requirements and system design | ✅ Complete (approved 2026-11-23) |
| 2 | Repository and environment setup | ✅ Complete — pending user review |
| 2b | Limitation fixes: navigator data model + new migration, custom JWT auth, official-source reachability probe | ✅ Complete — pending user review |
| 3 | Agent schemas and tool definitions (Python Pydantic schemas mirroring the .NET model, typed tool signatures) | ✅ Complete — pending user review |
| 4 | Discovery Agent | ✅ Complete — pending user review (Gemini search path tested with fakes; live search at Phase 11) |
| 5 | Extraction Agent | ✅ Complete — pending user review (Gemini extraction/OCR tested with fakes; live at Phase 11) |
| 6 | Verification Agent | ✅ Complete — pending user review (fully deterministic; no Gemini needed) |
| 7 | Eligibility engine | ✅ Complete — pending user review (deterministic; 110 tests incl. 64-case false-eligible sweep) |
| 8 | Application Planning Agent | ✅ Complete — pending user review (AI wording tested with fakes; live at Phase 11) |
| 9 | Orchestrator integration (.NET run API, worker, event relay) | ✅ Complete — migration `NavigatorRuns` applied to `RaahAi` and verified (2026-11-23) |
| 10 | Frontend integration (3 screens) | ✅ Complete — branded polish 2026-11-24 (D-027); 49 bUnit tests; screenshots verified at 1280/390 px |
| 11 | Testing and evaluation (live runs) | ✅ Live end-to-end runs done 2026-11-24 with a free Gemini API key (3 runs; see memory.md). Being repeated on Vertex AI: Gate 3c-a A/B extraction check, then PROFILE_1 and PROFILE_2 runs, each approved separately |
| 12 | Deployment and demonstration (Google Cloud credits) | 🟡 In progress — project `starry-diode-414116` on the Buildathon billing account, APIs enabled, $2 budget alert (2026-11-26); Gemini on Vertex AI with ADC (D-032), one connectivity call verified; cost controls (D-039). Not yet: Cloud Run deployment, service account, Secret Manager, database hosting |

## Completed work
- Earlier foundation (kept): solution layout, response contracts, exception handling, health endpoints, AI service client with service key,
  Blazor hosting, AI service skeleton (settings, service-key auth, JSON logging, body limit).
- Phase 2: ADK 2.15 / PyMuPDF 1.28.2 / BeautifulSoup / HTTPX installed and pinned; ADK APIs verified against installed source;
  dotnet-ef updated to 10.0.15; dev DB switched to `RaahAi`; SPA fallback integration test fixed; documentation rewritten for the new plan.

- Phase 2b: .NET entities replaced by the navigator model (Opportunity/Cycle/Source/Evidence/AND-OR requirements/Verification,
  AgentExecution/Steps/Evaluation/Plan/Tasks, StudentProfile/AcademicRecords); new `InitialSchema` applied to `RaahAi`;
  custom JWT auth (register/login/refresh/logout/me) with hashed rotating refresh tokens and rate limiting; reachability probe:
  HEC reachable (robots.txt 404 → no restrictions; homepage 200, redirects to `/english/Pages/default.aspx`); `gbeef.org.pk` NXDOMAIN.

- Phase 3: `ai-service/app/schemas/` (enums mirrored from .NET with a parity test; profile + academic record with exact
  marks→percentage and inconsistency flag; typed, unit-aware AND/OR requirement tree; extraction output with per-field evidence;
  verification, eligibility, plan, step-event, run-request (consent required) and final-report contracts; tool I/O models);
  `app/tools/registry.py` (7 typed tools, owning agent, LLM use, no side effects); `app/sources/` allowlist (HEC, DOEC GB; exact-host matching).

- Phase 4: `tools/safe_fetch.py` (allowlist, public-IP check, manual re-validated redirects, RFC 9309 robots, per-host interval,
  size caps, content-type/magic checks, bounded retries); `tools/html_text.py` (subtractive boilerplate removal, sections, links);
  `workflow/events.py` (StepRecorder); `agents/search.py` (ADK LlmAgent + google_search, grounding-metadata URLs only, redirect resolver);
  `agents/discovery.py` (entry-page crawl, deterministic scoring, dedupe, fair per-source cap, optional search).
  Live no-LLM run 2026-11-23: 10/10 entry pages retrieved, 0 failures, 20 candidates incl. DOEC GB criteria pages (general, engineering,
  medical, NEST scholarships) and HEC announcements (Commonwealth, Kuwait, SAARC scholarship pages).

- Swagger (Swashbuckle 11.0.1, Development only, Bearer "Authorize", padlock only on [Authorize] endpoints); built-in OpenAPI removed.
- Phase 5: `tools/pdf_text.py` (PyMuPDF per-page text, scanned-page flag), `tools/ocr.py` (Gemini OCR of flagged pages only),
  `llm/structured.py` (`StructuredLlm`; ADK LlmAgent with output_schema + static_instruction; one repair attempt),
  `agents/extraction.py` (reuse discovery pages, fetch HTML/PDF, fenced prompt `prompts/extraction.v1.md`, deterministic conversion of the
  flat `LlmExtraction` into `ExtractedOpportunity`). Live no-LLM run: 6/6 documents retrieved, incl. real DOEC GB criteria text
  (NEST Scholarships: GB citizenship, 50 % in HSSC; Engineering: minimum 60 % in HSSC/F.Sc).
- Phase 6: `verification/evidence.py` (word-sequence verbatim matcher, shared with Extraction), `verification/checks.py`
  (8 deterministic checks + status precedence Rejected > Expired > RecheckRequired > NeedsReview > Verified), `agents/verification.py`
  (per-opportunity steps, `OpportunityRecord` with factual fallbacks: page title, registered publisher, content-derived cycle label).
- Phase 7: `eligibility/engine.py` (leaf rules, three-valued AND/OR, classification), `eligibility/geography.py` (GB districts → region,
  aliases), `agents/eligibility.py`. `NumberValue.out_of` added (marks totals) and extraction prompt bumped to `extraction.v2`.
  Demo: Ghanche student with GB domicile vs real NEST criteria → PotentiallyEligible (domicile + 50 % met; university criteria to confirm).
- Phase 8: `agents/planning.py` (deterministic evidence-linked checklist; Gemini wording via `prompts/planning.v1.md` validated for
  invented numbers/links, submission/guarantee claims and false eligibility claims, template fallback; plans only for Eligible /
  PotentiallyEligible / Unverified; fixed disclaimer). Phase 9 mapping note: plan `officialSourceUrl`/`summarySource`/`disclaimer`
  are not .NET columns (disclaimer is constant; source URL is on the cycle's sources).
- Resolved: .NET `Opportunities.OpportunityType` made nullable (D-020, migration `NavigatorRuns`, applied 2026-11-23).
- Known gap for Phase 9: document selection takes the top-6 by score (picked the DOEC downloads date list, not HEC pages);
  the orchestrator should select per source and skip list-only pages.

- Phase 10: Blazor client — sign in / register, `/start` (profile + academic results + natural-language request + AI-processing
  consent), `/runs/{id}` (live stage strip and real step list, polled with `afterSequence`), `/runs/{id}/results` (opportunity cards:
  classification, verification, met / not met / to confirm with evidence quotes, deadline or "not stated", official links, Official vs
  Suggestion checklist, disclaimer, demo-data label, verification issues), `/runs` history. Token handling: access token in memory, refresh
  token in localStorage, single-flight refresh and one retry in `AuthorizedHandler`; return URLs restricted to the site. Design tokens in
  `wwwroot/css/tokens.css`; no component library.

- Fix (2026-11-23): frontend "405" — Visual Studio also started Raah.Client on its own DevServer (ports 5205/7173), which
  answers API POSTs with 405 (Allow: GET, HEAD). Removed the client's launch profile and DevServer package; Raah.Api profiles
  gained `inspectUri` (WASM debugging through the host) and an "https (open app)" profile.
- Fix (2026-11-23): `Invalid column name 'ResultJson'` — cause: migration `NavigatorRuns` not applied to `RaahAi`; applied and verified.
  Hardening: the run worker no longer stops the API host if startup recovery fails, and marks a run Failed on any unexpected
  processing error (previously such a run could stay "in progress"). Regression test added.

## Known blockers / dependencies
- GBEEF official domain unknown — `gbeef.org.pk` does not resolve; DOEC GB (`www.doecgb.gov.pk`, user-supplied) used as the GB source (D-015).
- Gemini API key — user provided at Phase 11; replaced 2026-11-26 by Vertex AI with Application Default Credentials on the
  Buildathon project (D-032). Tests always use a fake model; deterministic parts run without any AI access.
- Google Cloud project + credits — done 2026-11-26 (see docs/CLOUD_USAGE.md).
- Official sites may block or rate-limit automated access — discovered at Phase 4.

## Acceptance criteria (Buildathon-ready)
Real profile submitted · orchestrator plans and executes · each agent performs its task · real official sources retrieved · details extracted ·
evidence checked · deterministic eligibility · recommendations cite sources · actionable guidance · execution visible in UI ·
end-to-end demo works · tests cover eligibility and workflow · limitations documented.
