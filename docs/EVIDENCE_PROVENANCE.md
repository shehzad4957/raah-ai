# Evidence Provenance

Status: per-run evidence since Phase 6; change history since **Gate 2c (2026-12-12, D-045)**.

## What every important fact carries

| Question | Where it is answered |
|---|---|
| Which page says so? | `ExtractedEvidence.SourceId` → `OpportunitySources` (URL, URL hash, domain, title, content type, content fingerprint, retrieved/checked times, reachable) |
| What exactly does it say? | `ExtractedEvidence.Passage` (verbatim) and `Locator` (PDF page or section heading) |
| Was the quote checked? | `ExtractedEvidence.VerifiedAt` — set when every check of the cycle passed (verbatim match, official domain, required fields, dates, freshness, no conflicts); null otherwise. Per-check detail: `VerificationResults.ChecksJson` |
| Which prompt extracted it? | `ExtractedEvidence.PromptVersion` (e.g. `extraction.v3`), from `extractionPromptVersion` in the AI service's cycle record |
| Which run, model and cost? | `AgentExecutions` + `AgentExecutionSteps` (trace, incl. the `ai_usage` step) |
| Who decided eligibility, with which rules? | `EligibilityEvaluations` (matched / failed / missing, `EngineVersion`) — deterministic engine only |

Rows written before 2026-12-12 have `VerifiedAt` and `PromptVersion` null (unknown, not guessed).

## Verification statuses
Discovered · Extracted · NeedsReview · Verified · Rejected · Expired · RecheckRequired (shared with Python; precedence D-033).
The brief's "Conflicted" and "PendingVerification" map to **NeedsReview** with the reason in `VerificationResults.ConflictsJson`.

## When an official page changes (Gate 2c)

A cycle (one intake, e.g. "Spring 2027") is never overwritten. When a later reading of an existing cycle states different facts:

1. **Detect** — `CycleFacts` compares the reading with the stored cycle: dates, application link, target level, required document
   names, requirement tree (type, operator, value, mandatory, AND/OR grouping). Wording, order, case and number formatting are
   ignored, so the model rephrasing a page is not a change. The page's previous content fingerprint is kept for the comparison.
2. **Keep** — the reading is stored as a `CycleRevisions` row (facts JSON, readable list of changes, whether the page fingerprint
   changed, prompt version, the run that first saw it). Seeing the same version again updates `LastSeenAt` / `TimesSeen` only.
3. **Flag** — a Verified cycle becomes NeedsReview, and the new verification result names the revision in its conflicts.
   Stronger statuses (Rejected, Expired, RecheckRequired) are kept.
4. **Tell the student** — the run's report gets a note: the official source now states different details than when RAAH stored the
   intake, which ones, and that the details shown are from the latest reading (which itself passed verbatim verification).
5. **Controlled update** — a revision is `PendingReview` until a person accepts or rejects it. A version already reviewed is not
   flagged again. *The review screen/API is not built yet* (roadmap); until then revisions are reviewed in the database.

Cycles without a stated label are already labelled by content fingerprint (`unlabelled-<hash>`), so a changed page creates a new
cycle row rather than a revision.

## Known limits
- "Other" requirements carry only wording; a change confined to an "Other" text is not detected (documented in `CycleFacts`).
- Accepting a revision does not yet change the stored cycle; that controlled step needs its own design and approval.
