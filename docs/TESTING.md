# Testing

## Suites
| Suite | Scope | Current |
|---|---|---|
| `ai-service/tests` (pytest) | Service auth/health/limits; enum parity with .NET; profile (percentages, rounding, marks consistency, CGPA, age boundaries, JSON wire format); requirement tree validation; contracts (consent, terminal report, official-task evidence); tool registry; source allowlist (host spoofing, credentials, ports, schemes) | 82 passed (1 Starlette deprecation warning from its TestClient) |
| `tests/Raah.Domain.Tests` | Email normalization, refresh-token lifecycle, cycle expiry, terminal workflow states | 13 passed |
| `tests/Raah.Application.Tests` | Paging contracts; AuthService with in-memory fakes (register, validation, login, rotation, reuse detection, expiry, logout ownership) | 20 passed |
| `tests/Raah.Api.IntegrationTests` | Real SQL Server `RaahAi_Test`: health, routing/SPA fallback, persistence + check constraints, exception mapping, AI client, PBKDF2, JWT, auth endpoints end-to-end, rate limit | 39 passed |

Phase 4 adds `test_html_text.py` (real DOEC/HEC fixtures), `test_safe_fetch.py` (21 SSRF/robots/redirect/retry/size/rate cases with
`httpx.MockTransport` and a fake resolver), `test_discovery.py` (crawl, failure recording, ranking, fair cap, search filtering, ADK grounding
parsing, redirect resolver). Fixtures: `ai-service/tests/fixtures/pages/` (captured 2026-11-23, see `manifest.json`).

Phase 5 adds `test_pdf_and_ocr.py` (generated text/scanned/corrupt/encrypted PDFs via `tests/pdf_factory.py`; OCR success, failure, empty,
limit) and `test_extraction.py` (fake model output for the real DOEC criteria page; evidence locators; no-guess conversion; OR groups; index
pages; invalid output; no-Gemini path; PDF candidates; prompt-injection fencing; repair-once logic).

Phase 6 adds `test_verification.py` (16): matcher tolerance/paraphrase/short passages; Verified on the real DOEC page; one fabricated quote →
NeedsReview; all fabricated → Rejected; unofficial/unretrieved → Rejected; missing evidence; Expired vs open; unverified deadline not judged;
inconsistent dates; stale → RecheckRequired; off-allowlist application link; cross-source conflicts; record fallbacks; agent steps.

Phase 7 adds `test_eligibility.py` (110): percentage boundaries from marks (74.00 vs 74.01), inconsistent stated %, CGPA not converted,
missing marks, qualification chosen from wording, marks totals, age on closing date (birthday boundary), domicile by district/region/alias,
region not substituted for domicile, income ceiling, degree In/NotIn, nationality/level, university, OR met/failed/undetermined, optional
failure, unstructured, failure precedence, no requirements, unverified statuses, expired/closed/closing-today, the demo NEST scenario, and a
64-case sweep asserting Eligible ⇔ every mandatory requirement met.

Phase 8 adds `test_planning.py` (11), running extraction conversion → verification → record → eligibility → planning on a NEST-style
fixture: grounded checklist order/evidence/due date, missing-profile tasks, no invented deadline/link, university confirmation task,
unverified plan, template + disclaimer, NotEligible note, accepted AI wording, five rejection cases, fallback on rejection/error, fenced facts.

Phase 9 adds `test_workflow.py` (14: full ADK-runner run, no-Gemini honesty, NeedsInfo before research, NL parsing + merge, cached vs stale
records, unreachable sources, agent timeout, NeedsHumanReview escalation, document selection, profile parsing, NDJSON endpoint, error stream,
PII rejection) and .NET `ProfileAndRunTests` (11: profile privacy/validation, consent/profile rules, completed run with persisted cycle,
requirements, evidence, evaluation, plan and tasks; cache reuse without duplicate cycles; ownership; error and no-report streams;
redaction; per-user rate limit; abandoned-run recovery) plus run-stream client tests.

Phase 10 adds `tests/Raah.Client.Tests` (bUnit 2.15.2, 24): display labels/tones, status badge text, timeline pairing of Started/terminal
events and stage states (a single failed fetch is not a failed stage), opportunity card evidence/links/labels/unknown deadline/demo label/
verification issues, results ordering + missing info + limitations + empty and failed runs, run page incremental polling and NeedsInfo,
protected-page redirect with return URL, open-redirect-safe return URLs, failed login message, nested server-error mapping, token refresh
with request replay, failed refresh signs out.

Last full run: 2026-11-23 — 113 .NET tests passed (Domain 13, Application 20, Client 24, Integration 56), 0 failed; 295 pytest passed, 0 failed.
Later pytest runs: 2026-11-24 424 passed; 2026-11-26 503 passed, 0 failed (Vertex AI wiring `tests/test_vertex.py`; cost controls
`tests/test_usage.py`: thinking per operation, `thinking_budget` never sent, run cap uses spend + next call's worst case, failed /
timed-out / cancelled attempts recorded as possibly billed, MAX_TOKENS truncation for profile parsing at 1024 and OCR at 4096,
OCR and search usage recorded, log lines carry counts only). `tests/conftest.py` replaces `google.auth.default`, so no test can use
real Google credentials. .NET 2026-11-26: 150 passed, 0 failed (Domain 13, Application 20, Client 49, Integration 68).
(Run with `--artifacts-path` to a scratch folder while Visual Studio held the API's `bin/` folder.)
HTTP check: host page, tokens.css, app.css, Blazor runtime and Raah.Client.wasm served (200). A visual check in a browser was not possible in
this session (no browser tools) and is pending.
Live E2E (real Python service + real .NET API, no Gemini, DB `RaahAi_Test`): run accepted → 14 streamed steps saved → Completed with 1
result. Caveat: it reused a cached record left in `RaahAi_Test` by the integration tests (fixture data), so the live research path through
.NET was not exercised in that run; the research path was verified live in Python in Phases 4–5.
Live smoke run: Discovery + Extraction (no LLM) — 6/6 documents retrieved from DOEC GB; extraction honestly Skipped.
Live smoke run (not part of the suite): no-LLM discovery against real HEC + DOEC GB — 10/10 pages, 0 failures, 20 candidates.

## Mandatory eligibility cases (Phase 7)
Percentage from marks (814/1100 = 74.0%) · boundary equal to minimum · below minimum · provided % inconsistent with marks · CGPA without
source-cited conversion → NeedsVerification · age on reference date (birthday boundary) · domicile match / mismatch / unknown ·
income ≤ / > ceiling / unknown · AND and OR groups (nested) · optional criterion failed (not Not-eligible) · mandatory missing → Potentially
eligible · unverified opportunity → Unverified · expired cycle.

## Workflow and integration cases (Phases 4–9)
Tool execution with fake model · agent-to-agent typed hand-off · PDF text (text and scanned fixtures) · HTML extraction · safe fetch
(allowlist, private IP rejection, redirects, size limit, robots) · verification checks · orchestrator state transitions, retries, timeouts,
per-source failure isolation, duplicate source detection, human-review escalation · .NET worker persistence of streamed events.

## Evaluation (Phase 11)
See docs/AI_ARCHITECTURE.md → Evaluation. Commands (from `ai-service/`):
```
.\.venv\Scripts\python -m app.evaluation.run --suite eligibility
.\.venv\Scripts\python -m app.evaluation.run --suite extraction --llm gold-replay
.\.venv\Scripts\python -m app.evaluation.run --suite extraction --llm gemini      # Vertex AI: GOOGLE_CLOUD_PROJECT/LOCATION + LLM_MODEL + ADC; spends credit
```
Reports are written to `ai-service/evaluation/results/` (git-ignored). `tests/test_evaluation.py` (5) guards the dataset grid, the
engine-vs-labels agreement, the gold-replay self-check, the scorer's ability to detect a corrupted model, and the metric arithmetic.

## Commands
```
dotnet build Raah.slnx
dotnet test Raah.slnx
cd ai-service; .\.venv\Scripts\python -m pytest
```

2026-12-12 (Gate 2a): pytest 537 passed, 0 failed (+19 in `tests/test_context.py`: snapshot equality of the moved vocabulary
and limits, validation failures, safe YAML loading, never-inferred rule references, Dockerfile copy). Eligibility evaluation
(offline): 63 cases, 100 % agreement, 0 false-eligible. .NET unchanged (150 passed at the 2026-12-12 baseline).

2026-12-12 (Gate 2b): pytest 538 passed (+1 lookback/policy check). .NET 167 passed, 0 failed (Domain 13, Application 20,
Client 66 = 49 + 17 intake-status/deadline/card tests, Integration 68). Build: 0 compiler warnings, 12 NU1903 package advisory
warnings (F-13).

2026-12-12 (Gate 2c): pytest 539 passed (+1 prompt version on records). .NET 176 passed (Integration 77 = 68 + 9: revision kept
and cycle unchanged, same version counted once, rewording/order/case is not a change, reviewed revision not re-flagged, evidence
prompt version and verification time for Verified vs NeedsReview, and `CycleFactsTests` comparison rules). Migration exercised on
`RaahAi_Test` by the fixture and applied to `RaahAi`.

2026-12-12 (Gate 2d): .NET 179 passed (Integration 80 = 77 + 3: records from earlier runs with the newest reading per
cycle and no student data, rejected cycles not offered, selection rule newest-first with cap). pytest 539 passed. Slowest
integration test 3 s.

## Known failing tests
None.
