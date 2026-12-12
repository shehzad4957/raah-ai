# AI Architecture

Status: **Design approved (2026-11-23).** Implemented ✅: service skeleton, all schemas (`app/schemas/`), tool catalogue
(`app/tools/registry.py`), official-source allowlist (`app/sources/`). Agents and tool implementations: Phases 4–9.
Verified against installed `google-adk 2.15.0`.

## Implemented contracts (Phase 3)

| Module | Contents |
|---|---|
| `schemas/enums.py` | Enums identical to `Raah.Domain/Enums/Enums.cs` (`tests/test_enum_parity.py`), plus Python-only `ConditionOutcome`, `VerificationCheckName` |
| `schemas/profile.py` | `StudentProfile`, `AcademicRecord`; `percentage_from_marks` (exact Decimal, half-up, 814/1100 = 74.00); marks-derived % is authoritative, stated % differing by > 0.5 is flagged; CGPA needs a scale; `age_on(reference)` |
| `schemas/opportunity.py` | `Evidence`, `SourceDocument`, requirement tree (`GroupNode` And/Or, `ConditionNode` with typed `NumberValue`/`TextSetValue`/`LevelSetValue`; each condition type fixes its operator and unit), `ExtractedField[T]` (value + evidence, null = not stated), `ExtractedOpportunity`, `OpportunityRecord`/`OpportunityCycleRecord` |
| `schemas/verification.py`, `eligibility.py`, `plan.py`, `execution.py`, `tools.py` | `VerificationResult`; `EligibilityEvaluation`; `ApplicationPlan` (Official tasks must cite evidence); `RunRequest` (consent required), `StepEvent`, `FinalReport` (terminal state only); tool I/O |
| `tools/registry.py` | 7 tools: search_official_sources (LLM), fetch_official_page, get_pdf_text, ocr_scanned_pages (LLM), verify_opportunity, evaluate_eligibility, build_document_checklist — none mutate external state |
| `sources/official_sources.json` | `www.hec.gov.pk`, `www.doecgb.gov.pk` with observed entry pages; exact host match, http(s), default ports, no credentials |

Numbers are `Decimal` in Python and serialized as JSON numbers (readable by .NET `decimal`). All wire models are camelCase and reject unknown fields.

## ADK fundamentals used

- `LlmAgent` = Gemini model + instruction + tools. Tool = typed Python function (signature + docstring → function declaration).
  The model emits a function call, ADK executes it and returns the result to the model, until a final answer.
- ADK 2.15 supports `output_schema` together with `tools` (tools during reasoning, schema enforced on the final output) and
  `output_key` (stores the final output in session state).
- Each agent has `retry_config` and `timeout` fields.
- Custom orchestration: subclass `BaseAgent`, implement `_run_async_impl(ctx)` yielding `Event`s; sub-agents run via their own
  `run_async(ctx)`. `Runner` + `InMemorySessionService` drive a run. Built-in tools available: `google_search`, `url_context`.

## Service layout (`ai-service/app/`)

```
agents/        orchestrator.py (BaseAgent state machine), discovery.py, extraction.py, verification.py, eligibility.py, planning.py
workflow/      states.py (WorkflowState enum), events.py (StepEvent), runner.py (ADK Runner wiring, NDJSON streaming)
tools/         safe_fetch.py, search.py, html_text.py, pdf_text.py, ocr.py
eligibility/   engine.py, rules.py, percentages.py      (pure, no LLM)
verification/  checks.py                                (pure, no LLM)
schemas/       profile.py, opportunity.py, evidence.py, verification.py, eligibility.py, plan.py, execution.py
sources/       official_sources.json (allowlist + entry pages)
api/           health.py ✅, runs.py
config/ ✅  core/ ✅ (service key, JSON logging, request size limit)
context/       loader.py, models.py, validate.py — Education Context Layer (D-043, docs/CONTEXT_ARCHITECTURE.md)
../education-context/   reviewed YAML: terminology/, regional-policies/, operational/
prompts/       versioned prompt files
evaluation/    datasets/ (manually verified records + profiles), run.py
```

## Discovery Agent (implemented, Phase 4)

1. **Crawl** every entry page in `sources/official_sources.json` through `SafeFetcher` (one recorded step per page; failures recorded with reason).
2. **Extract** text/links with `extract_page_text` — content root = `<main>/<article>/[role=main]` only if it holds ≥ 20 % of the text,
   otherwise `<body>`; boilerplate removed by subtraction (nav/header/footer/aside tags, nav/menu/footer/breadcrumb/sitemap/social classes);
   `<form>` kept (SharePoint wraps whole pages in one form); `<h6>` wrapping lists treated as content.
3. **Score** links deterministically: weighted terms (scholarship, criteria, eligibility, nomination, merit, stipend, admission, announcement …),
   +2 per profile term (degree/region/district words), +1 for PDFs, 0 for account/social/contact/jobs links; links need score ≥ 3.
4. **Search** (optional): 3 deterministic queries (degree + region + `site:` per source). `GeminiGroundedSearch` = ADK `LlmAgent` with
   built-in `google_search`; only `grounding_metadata.grounding_chunks[].web.uri` is used (model text ignored → no invented URLs);
   Google redirect links resolved by reading the Location header from `vertexaisearch.cloud.google.com` only; kept only if allowlisted.
   Without Gemini the step is recorded as Skipped and a note is added to the result.
5. **Dedupe** by canonical URL (case, default ports, fragments, trailing and repeated slashes); **cap** with round-robin across sources.

Output `DiscoveryResult` {candidates (url, title, source, pdf, found_via, score, matched_terms), fetched pages, failures, search_performed, notes}.

## Extraction Agent (implemented, Phase 5)

1. **Text**: reuse pages already fetched by Discovery; otherwise fetch via `SafeFetcher` — HTML → `extract_page_text`; PDF → `extract_pdf_text`
   (PyMuPDF, per page; pages with < 25 chars flagged `needs_ocr`) → `apply_ocr` (Gemini image call for flagged pages only, max 10; failures,
   empty results and limits are reported as notes). Documents are capped at 30,000 characters (`truncated` flag).
2. **Prompt**: instruction `prompts/extraction.v1.md` (version recorded in `ExtractionResult.prompt_version`) sent as ADK `static_instruction`
   (never templated). Content goes in the user message between `BEGIN_UNTRUSTED_SOURCE`/`END_UNTRUSTED_SOURCE`; marker text inside the
   content is replaced so it cannot close the fence.
3. **Model**: `StructuredLlm.generate(schema=LlmExtraction)` — a flat, Gemini-friendly schema (value + verbatim quote per field, flat
   conditions with optional `any_of_group`). Invalid JSON → one repair prompt with the validation errors → `LlmOutputError`.
4. **Conversion (deterministic)** into `ExtractedOpportunity`: dates must be ISO or become unknown; unknown enum values/levels dropped with
   notes; non-absolute URLs dropped; conditions that violate the type/operator/unit rules become `Other` (never coerced); conditions sharing an
   `any_of_group` become an OR group under a top-level AND; each quote is located in the source segments (HTML headings count as source
   text) to set the evidence locator — unlocatable quotes keep `locator=None` and add a note for Verification.
5. Index/list pages (`describes_specific_opportunity=false`) are skipped with a reason. Without Gemini: documents are retrieved, extraction is
   recorded as Skipped with a note.

## Agents

| Agent | LLM? | Tools | Output |
|---|---|---|---|
| Orchestrator | profile parsing only | — | WorkflowState transitions, FinalReport |
| Discovery | yes (query generation, relevance) | `google_search` grounding, `fetch_official_page`, `list_links` | `DiscoveredSource[]` (official-domain only, deduplicated) |
| Extraction | yes (field extraction, OCR of scanned pages) | `get_page_text`, `get_pdf_text` | `ExtractedOpportunity` with per-field `Evidence` |
| Verification | **no** for decisions | deterministic checks | `VerificationResult` (status + per-check results) |
| Eligibility | **no** | eligibility engine | `EligibilityEvaluation` |
| Planning | yes (wording only) | checklist builder | `ApplicationPlan` (official vs suggested items) |

Discovery also visits the configured entry pages of each official source directly (deterministic), so live discovery works even if
search grounding returns nothing. Grounding redirect URLs are resolved and re-checked against the allowlist.

## Verification Agent (implemented, Phase 6 — deterministic)

Evidence matching (`verification/evidence.py`, also used by Extraction): passage and source reduced to lower-case word sequences; the passage
must occur contiguously (typography-insensitive, paraphrase-sensitive); < 2 words never counts. HTML headings are searchable; PDF page labels are not.

| Check | Fails when | Effect |
|---|---|---|
| SourceReachable | a cited source was not retrieved in this run | Rejected |
| OfficialDomain | a source or evidence URL is off the allowlist | Rejected |
| OfficialDomain (application_url) | application link host not allowlisted | NeedsReview |
| EvidenceMatched (per passage) | passage not found verbatim in its cited source | NeedsReview; **all** unmatched → Rejected |
| RequiredFieldsEvidenced | no name, or a stated value / any condition lacks evidence | NeedsReview |
| DatesConsistent | closes_on < opens_on | NeedsReview (closing date not stored) |
| NotExpired | verified closes_on < today (unverified deadlines are not judged) | Expired |
| Fresh | retrieval older than 7 days or unknown | RecheckRequired |
| NoConflicts | same name from different sources with different deadline or min %/marks | NeedsReview |

Precedence: Rejected > Expired > RecheckRequired > NeedsReview > Verified. Unknown deadline is not a failure ("deadline not stated").
`build_record` creates the stored `OpportunityRecord` (with `extractionPromptVersion` since Gate 2c); missing name → page title, missing sponsor → registered publisher, missing cycle →
`unlabelled-<content hash>`, missing type → null (never guessed).

## Eligibility engine (implemented, Phase 7 — deterministic, `app/eligibility/engine.py`, version 1.0.0)

| Condition | Rule |
|---|---|
| MinPercentage | Qualifying record chosen by the requirement's wording (HSSC/F.Sc/FA/ICS → Intermediate; Matric/SSC → Matric; Bachelor/BSc → Bachelors …), else by target level (Bachelors → Intermediate, Masters → Bachelors …), else highest record; named in the explanation. Marks-derived % is authoritative; inconsistent stated % noted. CGPA never converted → Missing |
| MinMarks | Compared only when the requirement states `out_of` and it equals the student's total; otherwise Unverifiable |
| MinAge / MaxAge | Completed years on the closing date (or today if unknown) |
| MaxHouseholdIncome | Monthly PKR ≤ limit |
| Domicile | Student's domicile only (home region is not a substitute); a known GB district satisfies "Gilgit-Baltistan" |
| Region / Nationality | Normalized place match with aliases (GB, Pakistani → Pakistan) |
| DegreeProgram | Every significant word of the eligible programme appears in the intended degree; NotIn supported |
| EducationLevel | Profile level in the set |
| University | Missing (depends on the student's choice) |
| Other / no value | Unverifiable |

Groups: AND fails on a failed mandatory child, is undetermined if a mandatory child is undetermined; OR is met if any alternative is met
(other alternatives not reported), failed only if all fail. Optional failures never disqualify.
Classification order: closed (verified closing date < today) or Expired → NotEligible; not Verified → Unverified (details shown as indicative);
tree failed → NotEligible; undetermined or no requirements → PotentiallyEligible; all met → Eligible.
Output: matched / failed / missing results with actual vs expected values, evidence, templated explanation, `missingProfileFields` to ask for.
The GB district list (`eligibility/geography.py`) must be re-checked against the official Government of Gilgit-Baltistan list.

## Planning Agent (implemented, Phase 8)

Deterministic checklist (`build_checklist`), in order: (Unverified) confirm details on the source · add missing profile fields (Suggested) ·
confirm each unverifiable requirement / eligible-university list (Official + evidence) · prepare each required document (Official) ·
procedure steps (Official) · submit yourself before the stated closing date (Official, `dueOn` = closing date) or "find the deadline"
(Suggested) · apply through the official link (Official) or visit the source page (Suggested). An Official task without evidence is
downgraded to Suggested. No invented intermediate dates.
AI wording (`write_plan_summary`, `prompts/planning.v1.md`): facts JSON fenced as untrusted; output `LlmPlanText` (summary ≤ 1500 chars,
≤ 5 suggestions) is rejected if it contains numbers or links absent from the facts, numbers/links in suggestions, submission/guarantee
claims, or "you are eligible" when the result is not Eligible → template summary + note. NotEligible results get no plan, only the reason.
Every plan carries `PLAN_DISCLAIMER` (RAAH never submits; the sponsor decides).

## LLM usage limits and safety

Per-run caps (configurable): search queries, pages fetched, extraction calls. Temperature ≤ 0.2 for extraction. Fetched content is wrapped
in delimiters and labelled untrusted; output is schema-validated; any URL in model output must match a fetched source.
Consent flag required before any profile field reaches Gemini; only fields needed for the task are sent.

## Evaluation (implemented, Phase 11 — key-independent part)

Dataset `ai-service/evaluation/datasets/v1/` (see its README; **draft labels, pending human review**): 5 real DOEC GB criteria pages with
gold extractions, 3 synthetic cases, 7 profiles, 56 hand-derived expected classifications. Harness `app/evaluation/`:

| Suite | Measures | Needs Gemini |
|---|---|---|
| `eligibility` | Gold extraction → production `convert` → `verify` (real pages must verify) → `build_record` → engine; accuracy, per-class precision/recall, confusion matrix, **false-eligible list**, mismatches | No |
| `extraction --llm gemini` | Condition recall/precision (matched by evidence passage), structure accuracy (type/operator/value/unit/mandatory), name accuracy, evidence correctness, unsupported claims, hallucinated fields (dates/links not in the source), verified rate, seconds/document, token usage | Yes |
| `extraction --llm gold-replay` | Self-check of the scoring pipeline (must be perfect) | No |

Results so far (2026-11-23):
- Eligibility: 56/56 agree with the hand labels, 0 false-eligible, 0 dataset problems (all real-page gold quotes verify verbatim).
  The labels and the engine were written by the same author, so this shows consistency, not independent correctness.
- Gold-replay: 100 % on all metrics (pipeline check only). A corrupted-model test proves the scorer detects misses, misreadings,
  hallucinated deadlines and fabricated quotes.
- Gemini extraction: **not yet run** (no API key).

Cost: `GeminiStructuredLlm.usage` accumulates prompt/output tokens from ADK events; the extraction report includes them so cost per
document = tokens × the current published price for the configured model.
