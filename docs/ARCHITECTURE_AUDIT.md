# Architecture Audit — Next-Generation Programme, Phase 1

Date: 2026-12-12. Baseline commit `52416bd`, clean working tree.
Scope: the whole repository (docs, .NET solution, AI service, deployment, tests) against the "RAAH AI Next Generation" brief
(WrenAI-inspired context layer, knowledge management, provenance, freshness, reliability, security, evaluation).

Method: read `CLAUDE.md`, `memory.md`, every `docs/*.md`, the orchestrator and workflow runner, source registry, terminology and
geography modules, relevance filter, .NET run pipeline (`RunService`, queue, worker, processor, result writer), domain entities and
enums, deployment service definitions and Dockerfiles; ran both test suites. Each finding cites the code it rests on.

## 1. Baseline verification (executed 2026-12-12)

| Suite | Command | Result |
|---|---|---|
| Python (`ai-service/tests`) | `.venv\Scripts\python -m pytest` | **518 passed**, 0 failed, 1 warning (known Starlette TestClient deprecation) |
| .NET (`Raah.slnx`) | `dotnet test Raah.slnx --artifacts-path <scratch>` | **150 passed**, 0 failed — Domain 13, Application 20, Client 49, API integration 68 (real SQL Server `RaahAi_Test`) |

Both totals match the last recorded run in `docs/TESTING.md` (2026-11-26), so the baseline is stable. No live AI calls were made.

## 2. Summary verdict

RAAH is **not** a "basic multi-agent scholarship app". Most of what the brief asks for already exists in a disciplined form:
a deterministic orchestrator state machine (D-005/D-037), typed Pydantic hand-offs, a fully deterministic verification agent with
verbatim evidence matching (D-033), a three-valued eligibility engine biased against false "Eligible" (D-034), an official-source
allowlist with SSRF/robots/size guards, per-run AI cost caps with a usage ledger (D-039), a hand-labelled evaluation harness
(D-038), owner-only data access, and append-only opportunity cycles.

The real gaps are narrower and are mostly about **knowledge over time** rather than single runs:

1. Semantic/terminology context is hard-coded and scattered across four Python modules (no versioned, validated context layer).
2. The normalized opportunity tables silently diverge from what students are shown when a source page changes.
3. Runtime knowledge reuse reads only the *single latest* run's JSON blob, not the opportunity tables.
4. No explicit opportunity lifecycle (Upcoming / Open / Closed / Unknown); "upcoming" intakes are shown as open.
5. Reliability: in-process queue (single instance), no user cancellation, no resume; documented trade-off D-036.
6. No daily per-user or global AI cost budget; `AuditLogs` table exists but nothing writes to it.

Nothing found requires a rewrite. Every recommended change is incremental and keeps the fixed stack.

## 3. What is implemented correctly (keep)

| Area | Evidence in code | Brief section satisfied |
|---|---|---|
| Deterministic orchestration, explicit states, per-agent timeout, per-source failure isolation | `ai-service/app/workflow/runner.py` (`Workflow.stages`, `_guarded`), `agents/orchestrator.py` | §7 (partly) |
| Clarification instead of assumptions | `NeedsInfo` when degree missing or level/result mismatch (`profile_parser.critical_missing`, D-022) | §7 clarification |
| Typed agent contracts | `app/schemas/*` (camelCase, `extra=forbid`), enum parity test with .NET (`tests/test_enum_parity.py`) | §6 |
| LLM never decides eligibility or verification | `eligibility/engine.py` (three-valued AND/OR), `verification/checks.py` (8 checks, precedence) | §6 agents 3–4 |
| Evidence on every important field; fabricated quotes caught | `verification/evidence.py` word-sequence matcher; `ExtractedEvidence` rows with locator | §8 (partly) |
| Append-only cycles, stable identifiers | `RunResultWriter.UpsertCycleAsync` never overwrites an existing cycle | §8 "never silently overwrite" |
| Source registry with trust kinds, aliases, fields, probe date, exclusion notes | `app/sources/official_sources.json` + `registry.py` (42 sources, validated with Pydantic) | §9 (partly) |
| SSRF guard, redirects re-validated, robots.txt, size/type limits, per-host pacing | `app/tools/safe_fetch.py` | §9 |
| Prompt-injection fencing, no tools in the extraction agent | `agents/extraction.py`, `static_instruction` | §9, §15 |
| AI cost controls | `llm/usage.py` ledger, `LLM_MAX_RUN_COST_USD` cap, per-operation thinking levels | §13, §14 (per run) |
| Auth and isolation | custom JWT, rotating hashed refresh tokens with reuse detection, owner-only runs/profiles (404), per-user run rate limit | §15 |
| Consent and minimisation | consent required per run, request text redacted, no names/emails sent to the AI service | §15 |
| Evaluation harness with gold labels, false-eligible tracking, A/B cost cap | `app/evaluation/`, `evaluation/datasets/v1/` | §17 |
| Containers run as non-root; AI service internal-only ingress on Cloud Run; secrets in Secret Manager | `Dockerfile` (`USER $APP_UID`), `ai-service/Dockerfile` (`USER raah`), `deploy/services/raah-ai.yaml` | §15, Phase 7 |

## 4. Findings

Severity: **H** = affects correctness/trust of what students see or cost exposure; **M** = reliability/maintainability;
**L** = polish. "Verified" = confirmed by reading the cited code; nothing below is assumed.

### F-1 (H) Normalized knowledge silently diverges from the displayed report when a source changes
`RunResultWriter.UpsertCycleAsync` keeps an existing cycle's requirements and evidence and only appends a `VerificationResult`.
When a page is re-read after the 7-day window and re-extracted under the **same cycle label** with different requirements, the new
tree is discarded without any record, while `AgentExecutions.ResultJson` (what the UI renders) contains the new values. The database
then holds requirements the student was never shown, and no change/conflict is flagged. `OpportunitySources.ContentHash` is
overwritten in place, so the content change itself is not kept either.
Brief §8 asks: detect change → re-extract → compare → flag conflicts → controlled update. Today step 1 is not recorded and steps 3–5 do
not exist.

Resolved 2026-12-12 by Gate 2c (D-045, `docs/EVIDENCE_PROVENANCE.md`); the review screen/API for revisions remains.

### F-2 (H) Runtime knowledge reuse uses only the latest run's JSON
`RunProcessor.RecentVerifiedRecordsAsync` sends the AI service the `results[].record` of the **single most recent** completed run
(any user, ≤ 7 days). If that run was for a different field (e.g. MBBS), a CS student gets no reuse even when CS records verified
yesterday exist two runs back; the opportunity tables are never queried. This wastes paid extraction calls and makes "knowledge"
depend on run order. (Privacy checked: only opportunity records are taken, not `profileUsed`; no student data crosses users.)

Resolved 2026-12-12 by Gate 2d (D-046).

### F-3 (M) Semantic context is hard-coded and scattered
Education terminology lives in code in four places: `schemas/enum_text.py` (level/type synonyms), `eligibility/geography.py`
(GB districts, aliases), `relevance/filter.py` (`FIELD_PHRASES`, stage phrases), and the prompt files. There is no single
reviewed, versioned, schema-validated place to add a district, synonym or field term, and no test that the same term means the same
thing everywhere (e.g. "bs" is a Bachelors synonym in `enum_text.py` and an undergraduate phrase in `filter.py`, maintained twice).
This is exactly the gap the WrenAI "context layer" idea addresses.

### F-4 (M) No explicit opportunity lifecycle; "upcoming" shown as open
`Display.Deadline` and `Display.Group` look only at `ClosesOn`. A cycle with `OpensOn` in the future is shown with "N days left"
like an open one. The brief's states (Open / Upcoming / Closed / Expired / Unknown) are not computed anywhere, and there is no
`NextReviewOn` per record — freshness is a single 7-day constant (`WorkflowLimits.freshness`, `RunProcessor.CacheWindow`, duplicated
in both services).

Resolved 2026-12-12 by Gate 2b (D-044).

### F-13 (H, security) NuGet packages with known high-severity advisories (found 2026-12-12, Gate 2b build)
`dotnet build` reports NU1903 for `Microsoft.Extensions.Validation` 10.0.15 (GHSA-rqwp-67g9-2w53; Raah.Client and test projects)
and `Microsoft.Bcl.Cryptography` 10.0.2 (GHSA-jhxf-6qff-p2jg; integration tests). Not introduced by this programme; the
advisories were published after the packages were pinned. Fix: patch-level updates (roadmap Gate 5c), then full test run.

### F-5 (M) Single-instance, non-resumable background processing (known, D-036)
`ChannelRunQueue` is in-memory; `RunWorker` processes one run at a time; on restart, unfinished runs are marked Failed (correctly —
no silent paid re-runs). Consequences: Cloud Run `maxScale` must stay 1 for the web service; a deploy during a run fails it; no
resume of completed stages. The `AgentExecutions.LeaseExpiresAt` column exists but is unused, so a database-lease worker is possible
without a schema change.

### F-6 (M) No user cancellation
No API endpoint or state for cancelling a run; the Python side cancels only when the backend disconnects (`api/runs.py`).
A `Cancelled` workflow state would be an enum addition shared with Python (string-stored, so no migration).

### F-7 (H for cost) No daily per-user or global AI budget
Per run: ≤ $0.75 (enforced). Per user: 5 runs per 10 minutes (rate limit), i.e. up to 720 runs/day in theory. The single sequential
worker bounds throughput (~2–3 min/run), but there is no daily ceiling per user or per deployment. The $2 Google budget only alerts.

### F-8 (M) Audit log table unused
`AuditLogs` is mapped (`ExecutionConfigurations.cs`) but no code writes to it. Security-relevant events (login, refresh-token reuse
detected, consent given, run started) are only in application logs.

### F-9 (L) Provenance fields partly implicit
Evidence rows lack their own verification timestamp/status (it lives per cycle in `VerificationResults.ChecksJson`) and
`ExtractedEvidence` has no extraction prompt version. The data is reconstructable but not queryable per fact.

Resolved 2026-12-12 by Gate 2c (`VerifiedAt`, `PromptVersion`).

### F-10 (L) Docs drift
`docs/ARCHITECTURE.md` still says "Phase 10 next" and shows `gbeef.org.pk`; `docs/AI_ARCHITECTURE.md` header says "agents: Phases
4–9" and the service-layout block lists files that do not exist (`workflow/states.py`, `eligibility/rules.py`). `docs/SECURITY.md`
lists consent/minimisation under "Planned" although Phase 9 implemented them. Code is correct; docs lag.

### F-11 (L) Least-privilege database login in Cloud SQL
`raah_app` is `db_owner` on `RaahAi` (docs/CLOUD_USAGE.md) because the same login runs migrations. Runtime only needs
read/write on tables. Separate migration and runtime logins would reduce blast radius.

### F-12 (L) Known accepted risks (documented, not new)
Refresh token in `localStorage` (XSS exposure; mitigated by no third-party scripts), DNS-rebinding window in `safe_fetch`
(allowlisted government hosts only), Starlette TestClient deprecation warning.

## 5. Brief items deliberately NOT recommended now

| Brief item | Recommendation | Reason |
|---|---|---|
| Vector database / embeddings (§5, §11) | Defer (D-011 stands; see D-041) | 42 sources, ≤ 8 documents per run, evidence is matched verbatim. No measured retrieval problem exists. Trigger to revisit: extraction examples or document corpus too large to select deterministically (e.g. > 200 verified documents per field), measured as missed matches in evaluation. |
| Rust, rewrite of either service | Reject | No technical reason; violates fixed stack. |
| Redis, Pub/Sub, extra microservices | Reject for now | SQL Server already holds durable run state; a lease-based worker covers multi-instance (D-042 proposal). |
| OpenTelemetry collector/exporter | Later (Phase 4) | Structured JSON logs and per-run step traces exist; add OTel when a backend to export to is chosen (Cloud Trace) — that has cost implications needing approval. |
| Load tests | Later (Phase 6) | Need a deployed environment; cloud cost needs approval. |
| Sample scholarships in context files | Never invent | Context files will hold terminology, geography and policies derived from existing verified sources only. |

## 6. Duplication and coupling notes

- Freshness window `7 days` defined twice (`WorkflowLimits.freshness`, `RunProcessor.CacheWindow`) — should come from one policy.
- "bs/bsc/fsc/hssc" vocabulary maintained in two modules (F-3).
- Relevance and discovery both normalise text with their own regex helpers (`_words`, `_normalise`, `word_string`) — acceptable,
  but the context layer should own a single normaliser for terminology lookups.
- .NET mirrors Python enums by hand; guarded by `test_enum_parity.py` (good). Any new state (e.g. `Cancelled`) must change both.

## 7. Where each brief section stands

| § | Topic | Status |
|---|---|---|
| 4 | Education Context Layer | **Missing** as a layer; content exists in code (F-3) and `official_sources.json` |
| 5 | Knowledge management | Partial: relational model good; reuse path weak (F-2); no vector retrieval (by decision) |
| 6 | Five agents | Implemented; contract improvements small |
| 7 | Orchestrator | Implemented; missing Cancelled/PartiallyCompleted, resume, retry of a failed stage |
| 8 | Evidence provenance | Partial: evidence strong per run; change history missing (F-1, F-9) |
| 9 | Source management | Implemented except per-source health tracking (last success/failure persisted) |
| 10 | Freshness | Partial (F-4) |
| 11 | Memory / retrieval | Partial; student data correctly isolated; shared knowledge = verified records only (correct) |
| 12 | Agent skills / workflows | `.claude/skills/` exist for development; runtime workflow docs missing |
| 13 | Observability | Partial: step trace + usage ledger; no OTel, no audit log (F-8) |
| 14 | Scalability | Single instance (F-5); no daily budgets (F-7) |
| 15 | Security | Strong; gaps F-7, F-8, F-11 |
| 16 | Database | Solid; additions needed only for F-1/F-4/F-9 |
| 17 | Evaluation | Implemented harness; no live extraction baseline yet (Gate 3c-a pending, costs credit) |
| 18 | Frontend | Implemented; lifecycle labels (F-4) and evidence view are the main gaps |
| 19 | Docs | Thorough; drift F-10 |
