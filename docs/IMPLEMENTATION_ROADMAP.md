# Implementation Roadmap — Next-Generation Programme

Started 2026-12-12. Source of findings: `docs/ARCHITECTURE_AUDIT.md` (F-1 … F-12). Decisions: `docs/DECISIONS.md` (D-040 onward).
The MVP phase history (Phases 1–12) stays in `docs/ROADMAP.md`. Progress is tracked in `memory.md` and in the Status column below.

Principles: incremental gates, each ending with build + tests + docs + a report and a pause for approval. No rewrite, fixed stack,
no invented education data, no new infrastructure without a measured need. Gates marked **Approval** change the database schema,
public contracts, cloud resources or spend credit, and are never started without the user's explicit go-ahead.

## Gate list

| Gate | Scope | Findings | Needs | Status |
|---|---|---|---|---|
| 1 | Audit, roadmap, decisions, baseline tests | all | — | ✅ Done 2026-12-12 (Python 518 / .NET 150 passed) |
| 2a | **Education Context Layer v1** (Python, no schema change): versioned YAML under `ai-service/education-context/` (terminology, fields, study stages, GB geography, operational policies) with Pydantic schemas, a validator CLI and tests; existing modules read from it; behaviour unchanged (all current tests still pass) | F-3, F-4 (policy source) | Approval (architecture) | ✅ Done 2026-12-12 (approved; Python 537 passed; `docs/CONTEXT_ARCHITECTURE.md`) |
| 2b | Opportunity lifecycle (Upcoming / Open / Closed / Unknown) computed deterministically in one place; one freshness policy shared by both services; UI labels | F-4 | — | ✅ Done 2026-12-12 (D-044; Python 538, .NET 167 passed) |
| 2c | **Provenance on change**: record source content changes and re-extracted requirement differences as conflicts/revisions instead of discarding them; per-fact verification time and prompt version | F-1, F-9 | **Approval (EF migration)** | ✅ Done 2026-12-12 (D-045; migration applied to `RaahAi`; Python 539, .NET 176) |
| 2c-r | Review of revisions: API/screen for users with the `opportunities.review` permission to accept or reject a `CycleRevision`, and the controlled update an acceptance makes | F-1 | **Approval (public API, behaviour)** | Planned |
| 2d | Knowledge reuse from the opportunity tables (recent verified cycles by source), replacing "latest run JSON only" | F-2 | Approval (behaviour change) | ✅ Done 2026-12-12 (D-046; Python 539, .NET 179) |
| 3a | Run cancellation (`Cancelled` state shared with Python, `POST runs/{id}/cancel`, owner-only) | F-6 | **Approval (public API + enum)** | Planned |
| 3b | Runtime workflow documents (`docs/AGENT_WORKFLOWS.md`) for discovery, extraction, verification, eligibility, planning, freshness review, evaluation — generated from what the code does | §12 | — | Planned |
| 3c | Context-aware extraction prompt (`extraction.v4` with glossary from the context layer) | §11 | **Approval (live A/B costs credit)** | Planned |
| 4a | Durable, multi-instance run processing via a SQL Server lease worker (uses existing `LeaseExpiresAt`), keeping `IRunQueue` | F-5 | Approval (D-042) | Planned |
| 4b | Audit log writes for security events (login, token reuse, consent, run start/cancel) | F-8 | — | Planned |
| 4c | OpenTelemetry tracing/metrics | §13 | Approval (export target may cost) | Later |
| 5a | Daily AI budgets per user and per deployment (fail closed with a clear message) | F-7 | Approval (behaviour) | Planned |
| 5b | Separate migration and runtime database logins in Cloud SQL | F-11 | **Approval (cloud change)** | Planned |
| 6 | Evaluation: context-layer regression set; Gate 3c-a live extraction A/B (pending since 2026-11-26) | §17 | **Approval (credit)** | Planned |
| 5c | Update NuGet packages with high-severity advisories (`Microsoft.Extensions.Validation` 10.0.15, `Microsoft.Bcl.Cryptography` 10.0.2) | F-13 | Approval (dependency change) | Planned |
| 7 | Production readiness: docs drift fixes (F-10), deployment/rollback runbook review | F-10 | Redeploy needs approval | Planned |

## Gate 2a design (approved and implemented 2026-12-12)

Problem (F-3): education meaning (what "FSc" is, which districts are in Gilgit-Baltistan, which words mean "Computing") is spread
over four Python modules and maintained twice in places. Nobody can review or extend it without editing code, and there is no
validation that the vocabulary is consistent.

Layout (inside the AI service, because the AI service owns rules and its container build context is `ai-service/`):
```
ai-service/education-context/
  README.md                     what each folder is, how to change it, review rule
  terminology/education-levels.yaml   level synonyms (Matric, Intermediate/FSc/HSSC/ICS/A-Level, Bachelors ...)
  terminology/opportunity-types.yaml  type synonyms (nomination / reserved seat -> Admission; stipend -> Scholarship)
  terminology/fields.yaml             field families and phrases (Computing, Engineering, Medical and health ...)
  terminology/study-stages.yaml       undergraduate / postgraduate phrases
  regional-policies/gilgit-baltistan.yaml  districts and place aliases (with "verify against the official list" status)
  operational/policies.yaml           freshness window, document budget, which facts are never inferred
```
- Every file carries `schemaVersion`, `reviewedOn`, `reviewStatus` (`draft` | `reviewed`) and, where it states a fact about the
  world, `sources` (URL or "existing code, D-024"). Only content that already exists in the code moves; nothing new is invented.
- `app/context/` loads files once, validates them with Pydantic (unknown keys rejected, duplicates rejected, a synonym may map to
  one meaning only), and exposes typed lookups. `python -m app.context.validate` checks all files (CI-friendly exit code).
- `enum_text.py`, `geography.py`, `relevance/filter.py` and `WorkflowLimits` read from the context; their public functions keep
  their signatures, so callers and the 518 existing tests are unchanged.
- Not in this gate: scholarship/university records (runtime data belongs in SQL Server), prompt changes, database import.

Alternatives: keep code constants (status quo, rejected: F-3); JSON instead of YAML (viable — the source registry is JSON — but YAML
allows comments, which reviewers need for "why" notes; PyYAML 6.0.4 is already installed as a declared dependency of google-adk, and
would be pinned explicitly); store in SQL Server (rejected for this content: it is reviewed configuration, belongs in version control).

Verification: validator passes on real files and fails on crafted bad files; new tests for loader and consistency; full pytest suite
must still pass with identical results; `.NET` untouched.
