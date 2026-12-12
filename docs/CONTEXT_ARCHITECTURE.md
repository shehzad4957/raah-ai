# Context Architecture

Status: **Gate 2a implemented (2026-12-12)** — structural/semantic terminology, regional geography and operational policies moved
from code into the Education Context Layer. Decision: D-043. Editing guide: `ai-service/education-context/README.md`.

## Problem
Education meaning (what "FSc" is, which districts are in Gilgit-Baltistan, which words mean "Computing", how long a read stays
fresh) was spread over four Python modules, partly duplicated, and could only be changed by editing code (audit finding F-3).
Every eligibility and relevance decision depends on it, so it needs review, provenance and validation like a rule set.

## Where each kind of knowledge lives

| Kind (brief §4) | Example | Home | Why there |
|---|---|---|---|
| Structural | What an opportunity, cycle, requirement, source, evidence is | Pydantic schemas (`ai-service/app/schemas/`) and EF entities (`src/Raah.Domain`), kept in parity by `test_enum_parity.py` | Types are code; they change with code |
| Semantic | Level, type, field and stage vocabulary; place aliases | `education-context/terminology/` ✅ | Reviewed meaning, changes without code |
| Business / policy | GB districts for domicile; later: documented regional quotas | `education-context/regional-policies/` ✅ (geography) | Each entry needs a source and a review status |
| Policy facts of one opportunity | "60 % in HSSC", closing date | SQL Server (cycles, requirements, evidence) | Runtime data, per cycle, never overwritten; extracted with evidence |
| Operational | Freshness window, documents per run, never-inferred rules | `education-context/operational/policies.yaml` ✅; source trust and allowlist in `app/sources/official_sources.json` | Reviewed operating limits |
| Behavioural | Confirmed extraction examples, human corrections | Evaluation gold labels (`ai-service/evaluation/datasets/`) today | Approved corrections feeding prompts are Gate 3c (approval needed) |

## How it works
1. Files are YAML with `schemaVersion`, `kind`, `reviewStatus`, `reviewedOn`, `provenance`. `yaml.safe_load` only.
2. `app/context/loader.py` validates every file with Pydantic (`app/context/models.py`), then cross-checks: one meaning per word,
   stage phrases agree with level words, field families equal the source registry's `FieldName`s, a place belongs to one region.
   Unknown files in the folder are errors (an ignored file would be a silent mistake).
3. It builds normalized, read-only lookups (`EducationContext`). The consuming modules read them at import time, so an invalid
   context stops the service at start-up.
4. `python -m app.context.validate` runs the same checks with a summary and lists draft files (exit 1 on error).

## Guarantees verified by tests (`ai-service/tests/test_context.py`)
- The loaded vocabulary and limits are identical to the hard-coded values they replaced (snapshot of commit `29271ec`).
- Every invalid case above is rejected with a readable message; YAML Python-object tags are refused.
- Every never-inferred rule points at a decision in `docs/DECISIONS.md` and at code that exists.
- The container image copies the folder.

- The .NET record lookback is never shorter than the longest freshness window the schema allows (one freshness owner, D-044).

## Not yet done (planned gates)
- Glossary from the context injected into the extraction prompt (`extraction.v4`) — Gate 3c, needs a paid A/B check.
- GB district list review against the official Government of Gilgit-Baltistan list (file is `draft`) — needs a human with the source.
