# Architectural Decisions

## D-001 Plan replaced by Agentic Navigator brief — Accepted (2026-11-23)
- Problem: original plan was a broad opportunity platform; the Buildathon needs a focused, demonstrable multi-agent system.
- Selected: orchestrator + 5 agents, end-to-end navigator flow. Platform features (accounts, admin CRUD) deferred.

## D-002 Keep the existing stack; SQL Server instead of PostgreSQL — Accepted (user, 2026-11-23)
- Options: SQL Server Express (installed, working); PostgreSQL (named in the new brief, not installed, cheaper on Cloud SQL).
- Selected: SQL Server. EF Core keeps a later provider switch modest. Trade-off: Cloud SQL for SQL Server costs more than PostgreSQL — revisit at Phase 12.

## D-003 New dev database `RaahAi`; legacy `RaahAi_Dev` untouched — Accepted
- The Phase-1 schema no longer fits. Rather than dropping `RaahAi_Dev` without explicit approval, development moves to a new database.

## D-004 Google ADK 2.15 as the agent framework — Accepted
- Verified in installed source: `output_schema` + `tools` together, `output_key`, per-agent `retry_config`/`timeout`, custom `BaseAgent`,
  built-in `google_search`/`url_context`. Alternatives (LangGraph, CrewAI, own loop) rejected: off-brief or less controlled.

## D-005 Orchestrator is a deterministic state machine (custom BaseAgent) — Accepted
- LLM-driven transfer between agents would make runs non-reproducible. Agents are called in an explicit order; the LLM works inside agents.

## D-006 Eligibility engine in Python, deterministic — Accepted (brief requirement)
- Supersedes the earlier ".NET Domain engine" decision. .NET stores evaluations only, so rules exist once.

## D-007 Verification decisions are deterministic — Accepted
- The LLM may extract; it never sets verification status or certifies genuineness. Uncertain → NeedsReview (human).

## D-008 PyMuPDF 1.28.2 (not 2.x) — Accepted
- 2.x hard-depends on onnxruntime/numpy/networkx layout extras (heavier image, more attack surface) not needed for text extraction.
- Licence: AGPL-3.0 — acceptable for the public repository; pypdf is the permissive fallback if that changes.

## D-009 Python does not access SQL Server; .NET persists streamed results — Accepted
- AI service streams NDJSON step events and a final report; the .NET run worker persists them. Client polls `runs/{id}`.

## D-010 Custom JWT authentication — Accepted (user, 2026-11-23; supersedes "auth deferred")
- Problem: anonymous runs leave student profiles, runs and results unowned; the user asked to resolve this limitation.
- Selected: custom users/roles/permissions (no ASP.NET Core Identity); PBKDF2-SHA256 (600k iterations, built-in API);
  15-min HS256 access tokens; 7-day refresh tokens stored as SHA-256 hashes, rotated on every use, reuse of a rotated token
  revokes the whole family; per-IP rate limit on register/login/refresh. Navigator runs will belong to the signed-in student.
- Trade-off: one more step in the demo (sign up), in exchange for private, owned data.

## D-011 No vector database initially — Accepted
- Few sources, small documents; evidence is matched against fetched text deterministically. Revisit only with measured need.

## D-012 Blazor WASM hosted by the API — Accepted (kept)
- One origin, no CORS, one deployable.
- Amended 2026-11-24 (user request): the client may also be started on its own in development (`dotnet run` on Raah.Client,
  http://localhost:5000). Client `ApiBaseUrl` (`wwwroot/appsettings.Development.json`) points it at the API; unset = same origin.
  The API allows only origins listed in `Cors:AllowedOrigins` (empty in base config, `http://localhost:5000` in Development);
  no wildcard, no credentials, only the `Authorization`/`Content-Type` headers; malformed origins fail startup.
  Production stays single-origin. Trade-off: one more config value to keep in sync with the client's dev port.

## D-013 Python 3.13 venv — Accepted (kept)
- System default 3.15 is too new for some native wheels.

## D-014 Run-centric relational model — Accepted (2026-11-23)
- Opportunity (stable identity) → OpportunityCycle (one intake, never overwritten) → sources, evidence, AND/OR requirement tree,
  verification results. AgentExecution → steps, evaluations → plans → tasks. Replaces the Phase-1 model; enum strings are shared
  with the Python schemas, so renaming an enum member is a breaking change.

## D-015 Initial official sources: HEC + DOEC GB — Accepted (2026-11-23)
- `gbeef.org.pk` (given in the brief) returns NXDOMAIN from local DNS and 8.8.8.8; no replacement domain is guessed, GBEEF stays out of the
  allowlist until its official address is known.
- The user supplied `https://www.doecgb.gov.pk/scholarships/apply-online` — Directorate of Education (Colleges) Gilgit-Baltistan, a government
  department. Probe 2026-11-23: robots.txt `User-agent: * / Disallow:` (all allowed); page 200. Site says it handles GB student stipends,
  merit scholarships in professional institutions and nominations for ~800 reserved seats; public pages exist for nomination criteria,
  universities/courses and seat distributions per category (medical, engineering, general, DVM/DPT/BS-agri/D-pharm), news & notices, downloads.
  At probe time: "No scholarship forms are currently open for applications." Applying requires a site login — RAAH only reads public pages.
- Initial allowlist: `www.hec.gov.pk`, `www.doecgb.gov.pk`. HEC announcements list
  (`/english/HECAnnouncements/Pages/Announcements.aspx`, linked from the homepage) added as an entry page after the live run showed the
  homepage has no scholarship links in its static HTML.

## D-020 Opportunity type may be unknown — Accepted (user approved additive migrations, 2026-11-23)
- Real pages do not always state the type; Python and .NET now both allow null. Migration `NavigatorRuns`.

## D-038 Evaluation through the production pipeline — Accepted (2026-11-23; renumbered from duplicate D-026 on 2026-11-26)
- Gold labels are written in the same flat `LlmExtraction` shape the model fills, so the eligibility suite exercises the real
  convert → verify → record → engine path, and gold quotes are themselves verified against the captured pages.
- Expected classifications are hand-derived, never generated by the engine (avoids circular scoring). Synthetic cases use a
  `synthetic://` scheme and are force-marked Verified only inside the eligibility suite. Labels stay DRAFT until a human reviews them.

## D-036 Runs: in-process queue + hosted worker, NDJSON stream, polling clients — Accepted (2026-11-23; renumbered from duplicate D-024 on 2026-11-26)
- `ChannelRunQueue` + `RunWorker` (one run at a time) in the API process; steps saved as they stream so the UI can poll
  `GET runs/{id}?afterSequence=n`. Unfinished runs from a previous process are marked Failed at startup (never silently re-run: paid calls).
  Trade-off: single instance only; Cloud Tasks / Pub/Sub can replace the queue behind `IRunQueue` for multi-instance deployment.

## D-037 Orchestrator = ADK custom agent over an explicit state machine — Accepted (implemented; renumbered from duplicate D-025 on 2026-11-26)
- `RaahOrchestrator(BaseAgent)` runs `Workflow.stages()` inside an ADK `InMemoryRunner`; the request enters via session state, every state
  change is an ADK event with `state_delta`, the typed final report is written to session state. Freshly verified records from the latest
  run (≤ 7 days, per-source freshness re-checked in Python) let the orchestrator skip discovery/extraction/verification.

## D-035 Plans: deterministic checklist, AI only for validated wording — Accepted (2026-11-23; renumbered from duplicate D-023 on 2026-11-26)
- The checklist (documents, steps, deadline, link) comes from verified data with evidence; Gemini may only phrase the summary and add
  labelled suggestions, and code rejects wording that introduces facts. The demo works fully without Gemini (template summaries).

## D-034 Eligibility semantics biased against false "Eligible" — Accepted (2026-11-23; renumbered from duplicate D-022 on 2026-11-26)
- Three-valued logic; any unknown or unstructured mandatory requirement prevents Eligible; no requirements → PotentiallyEligible.
- Domicile is not inferred from home region; CGPA is not converted; minimum marks need a stated, matching total; university conditions
  are Missing. Each choice trades some "Potentially eligible" answers for zero guessed "Eligible" answers.
- Closed/expired cycles are NotEligible (cannot apply), distinct from Unverified (information not confirmed).

## D-033 Verification by deterministic checks with explicit precedence — Accepted (2026-11-23; renumbered from duplicate D-021 on 2026-11-26)
- Fabricated quotes are the main hallucination risk; requiring verbatim word-sequence matches against the fetched text catches them without an
  LLM judge. A single unmatched passage → human review; nothing matching → rejected. Expiry is judged only from a verified deadline.

## D-019 Two-schema extraction (flat LLM schema → strict domain model) — Accepted (2026-11-23)
- Problem: the domain model uses recursive AND/OR trees, discriminated unions and generics; Gemini structured output supports only a
  JSON-schema subset, so forcing the domain model onto the model is fragile.
- Selected: Gemini fills a flat `LlmExtraction`; deterministic code builds and validates `ExtractedOpportunity`. Trade-off: one extra
  conversion layer, but every value passes domain validation and failures degrade to "unknown"/"Other" instead of guesses.
- Instructions use ADK `static_instruction` (sent literally) because `instruction` templates `{placeholders}` from session state.

## D-018 Swagger via Swashbuckle, Development only — Accepted (user, 2026-11-23)
- The user added Swashbuckle.AspNetCore 11.0.1. It conflicts with the built-in OpenAPI generator (Microsoft.OpenApi 3.x vs 2.x), and two
  generators would duplicate each other, so the built-in one was removed. Bearer scheme + operation filter marks only [Authorize] endpoints.
  Not exposed outside Development (API description is reconnaissance material in production).

## D-016 Discovery: deterministic crawl first, grounded search second — Accepted (2026-11-23)
- Search queries are built from region/degree words by code (an LLM is unnecessary here). Only grounding-metadata URLs are used, never the
  model's text, so the agent cannot introduce URLs that Google did not return. Discovery works without Gemini (search step Skipped, noted).

## D-017 HTML extraction by subtraction, tested on captured real pages — Accepted (2026-11-23)
- Guessing the "content" container failed on real CMS pages (HEC declares an empty role="main"; SharePoint wraps pages in a single form).
  Removing known boilerplate from the body is more robust. Real pages are stored in `ai-service/tests/fixtures/pages/` with a manifest
  (URL, fetch time, SHA-256) so tests never need the network.

## D-021 University official sources, selected by the student's target institution — Accepted (user, 2026-11-24)
- Problem: the allowlist held only HEC and DOEC GB, so a student aiming for COMSATS BS CS could only receive DOEC MBBS/DVM nominations.
- Selected: 20 university sources added to `official_sources.json` with `kind: "university"` and `aliases`. Every entry page was
  fetched through `SafeFetcher` on 2026-11-24 (robots, SSRF guard, size limit) and kept only if it returned readable HTML.
  Scholarship bodies (HEC, DOEC GB) are always crawled; a university is crawled only when `targetInstitution` names it
  (whole-word, case/punctuation-insensitive alias match). Search queries put the targeted university first.
- Excluded with reason (see each source's `notes`): www./wah./attock.comsats.edu.pk (403 to bots), islamabad.comsats.edu.pk
  (incomplete TLS chain), admissions.comsats.edu.pk (JavaScript-only), admission.uet.edu.pk (robots.txt disallows),
  PIEAS /admissions.cshtml (404).
- Trade-off: crawling all universities every run would be slow and would crowd the 20-candidate cap; targeting keeps runs small and
  relevant but finds nothing at a university the student did not name. Pages change: re-probe before demos.

## D-022 Ask before searching: degree required, education level must match results — Accepted (user, 2026-11-24)
- A run stops with NeedsInfo when `desiredDegree` is missing (results must be limited to the student's field) or when the stated
  education level differs from the highest academic record (`educationLevelMismatch`). The real case: "Bachelors" selected with only
  an Intermediate result made a Master's scholarship read "Bachelors satisfies Bachelors" — a false-eligible risk.
- The API rejects saving such a profile (field error on `educationLevel`); the form label is now "Highest qualification passed".
  An unstated level is taken from the highest result (a result proves the level was passed).
- `StudentProfiles.TargetInstitution` nvarchar(150) NULL added (migration `ProfileTargetInstitution`, additive; Down drops the
  column). It selects university sources (D-021). Prompt `profile.v2` parses it and defines education_level as "passed".

## D-023 Deterministic relevance filter (stage, field, institution) — Accepted (user, 2026-11-24)
- `ai-service/app/relevance/filter.py`, applied twice: on discovered pages (link text + URL path) before extraction, so irrelevant
  pages are never sent to Gemini; and on verified records (name, DegreeProgram conditions, mandatory EducationLevel conditions)
  before eligibility. Each pass is a `relevance_filter` step; removals are listed in the report notes with reasons.
- Drops only on positive evidence: other study stage (Master's/PhD for an Intermediate student, or vice versa), field families
  disjoint from the desired degree (Computing vs Medical/Engineering/Agriculture/Business/Law), or an admission published by a
  university other than the named target. Unknown field/stage, unrecognised desired degree, or no target = kept.
- No LLM involvement; keyword lists are whole-word and avoid ambiguous two-letter tokens. Trade-off: keyword families are coarse
  (e.g. "Engineering reserved seats" is dropped for a CS student although some engineering lists include computer engineering).

## D-024 Tolerant enum words; cached records must answer the current goal — Accepted (user, 2026-11-24)
- `app/schemas/enum_text.py` maps model-written types/levels case- and plural-insensitively plus documented synonyms
  (nomination / reserved or quota seat -> Admission; stipend -> Scholarship; FSc/HSSC/A-Level -> Intermediate ...). Unknown words
  stay unknown; an unknown level inside a requirement still makes it an 'Other' condition.
- Recent cached records replace research only if some are relevant to the goal and, when a university is named, at least one
  comes from it (`reusable_cached_records`). Before this, any fresh record skipped research, so a student whose earlier run
  cached only MBBS/DOEC records would never have COMSATS searched.

## D-025 Gemini call policy: retries, pacing, daily-quota circuit breaker — Accepted (2026-11-24)
- Measured on live runs: the free key allows 20 requests/day/model (`GenerateRequestsPerDayPerProjectPerModel-FreeTier`) and a
  small per-minute quota; Google Search grounding has its own small quota. Run 1 lost 6/6 extractions to HTTP 429; run 2 hit the
  daily cap, retried every call for ~60 s and timed out, losing an extracted result.
- `app/llm/gemini.py`: SDK `HttpRetryOptions` from settings (429/5xx, exponential backoff); a process-wide `CallGate` spacing calls
  `LLM_MIN_INTERVAL_SECONDS` apart (free key: 7); a breaker that, once Gemini reports an exhausted *daily* quota, fails later calls
  immediately until the reported reset. Discovery stops sending search queries after the first quota error. Reports say plainly
  that the AI usage limit was reached. `LLM_MODEL` switched to `gemini-3.5-flash` on 2026-11-24 after `gemini-2.5-flash`'s daily
  quota was used up (separate per-model quota). A paid/credited key (Phase 12) removes the constraint: set the interval to 0.

## D-026 Eligibility engine 1.1.0: University conditions use the target institution — Accepted (2026-11-24)
- Met when target and requirement resolve to the same registry university (alias-aware); Failed only when both resolve to known,
  different universities; unresolvable names stay Missing. Missing-field key renamed `targetUniversity` -> `targetInstitution`.
- Known limitation: "Eligible" means every requirement RAAH extracted is met. A source with few extracted conditions (e.g. a
  scholarship application form) can be Eligible on one condition; the UI says "every requirement RAAH could check".

## D-027 Branded, decision-first results UI — Accepted (user request, 2026-11-24)
- RAAH route mark (SVG, token colours) + راہ wordmark, Inter loaded, favicon. Results grouped by what to do (Worth applying /
  Check first / Not for you right now — closed opportunities never "worth applying"), a summary strip of real counts, key facts
  (deadline with days left, requirement tally, official source), collapsible evidence panels, relevance notes separated from
  limitations. Agent run page: connected stage stepper, steps grouped by stage. Verified with headless-Chrome screenshots at
  1280 px and 390 px against real run data.

## D-028 Sources by field: 39 universities, an admission body, featured lists — Accepted (user request, 2026-11-24)
- Added 19 sources after probing (plain HTTP, robots honoured, every entry page fetched through SafeFetcher): medical (KEMU, Nishtar,
  DUHS, NUMS, KMU, FJMU, RMU, LUMHS, AIMC, UVAS + AKU MBBS page), engineering (UET Taxila, MUET), agriculture (UAAR, SAU, AUP),
  business (IoBM), general (NUML, BZU, GCU), and UHS Lahore as `admission_body` (Punjab MBBS/BDS admissions).
- Not listed, with reasons in `notes`: PMDC (robots.txt HTTP 500 = disallow), Sukkur IBA and admissions.uettaxila (robots disallow),
  UAF, SZABIST, Lahore School of Economics (TLS errors), Khyber Medical College (HTTP 520), IST (no admission links).
- Each source has `fields`; `featured` lists per field order the universities read when the student names none (max 4, plus a
  home-region university, e.g. KIU for Gilgit-Baltistan). A named, recognised university replaces the field picks; admission bodies
  of the student's field are always read. The relevance institution check applies only to a recognised target.
- Trade-off: featured lists are curated judgement, not a ranking source; they live in data and are easy to change.

## D-029 Quota-saving switches: SEARCH_ENABLED, PLANNING_AI_WORDING — Accepted (user, 2026-11-24)
- Free key (D-025): Google Search grounding never succeeded and cost ~1 min per run; AI plan wording cost one call per result.
  Both are optional: with `SEARCH_ENABLED=false` discovery reads the official sources directly; with `PLANNING_AI_WORDING=false`
  plans use the rule-based summary (facts, checklist, evidence unchanged). Set both in `ai-service/.env` to false on 2026-11-24.
  Expected run: about 6 Gemini calls (page extraction, +1 if request text is given), 2–3 minutes. Re-enable with credits.

## D-030 Model fallback on the same key; page-level reuse of recent reads — Accepted (user, 2026-11-24)
- `LLM_FALLBACK_MODELS` (comma-separated): when a model reports its *daily* quota exhausted, its breaker trips and calls continue on
  the next model (`with_fallback` in `app/llm/gemini.py`; one pacing gate and breaker per model). Configured chain:
  gemini-3.5-flash -> gemini-2.5-flash -> gemini-3.1-flash-lite. Rotating keys from different Google accounts to multiply free quota
  was declined: it circumvents the Gemini API usage limits and risks suspension of the accounts.
- Pages verified within the freshness window (7 days) are reused per page (`split_by_recent_reads`): only unread relevant pages go
  to extraction, and reused pages do not consume the 6-document budget. Whole-run reuse (D-024) still applies when it fits.

## D-031 MBBS evaluation fixes: admission pages, wasted slots, label quotes — Accepted (user, 2026-11-24)
- Evaluation of a real MBBS run (Intermediate, GB): KEMU and NUMS admission pages were discarded as "general information"; a UHS
  merit list and a QAU scholarship took 2 of 6 slots, so DUHS and the NUMS MBBS page were never read; paraphrased sponsor/type
  quotes from the lite model sent every record to review.
- Prompt `extraction.v3`: a programme's admission page (how to apply, eligibility, entry test, admission through a central body,
  documents) is an Admission opportunity; merit/selection lists and results are not; quotes character-for-character, else null.
- Discovery skips merit/selection/result lists (squashed-text match) and named universities that do not offer the student's field
  (with a note). Reading budget 6 -> 8 documents.
- Verification: a descriptive label (sponsor, opportunity type, education levels) whose quote is not verbatim is dropped (left
  unknown, publisher falls back to the registered source name) instead of sending the record to review. Requirements, dates,
  name and links stay strict. Page-level reuse takes only Verified/Expired records; pages that needed review are read again.

## D-032 Gemini through Vertex AI with Application Default Credentials; no API key — Accepted (user, 2026-11-26)
- Replaces the Gemini Developer API key (D-025/D-030 context). Usage bills to project `starry-diode-414116` on the Buildathon credit
  billing account, which is also the credit-redemption evidence. The API-key route (`generativelanguage.googleapis.com`) is not
  enabled and the service has no API-key setting at all; the old key was removed from `ai-service/.env` but not revoked (the user
  decides that separately).
- One client configuration (`vertex_client_kwargs` in `app/llm/gemini.py`) for ADK agents and the OCR client: `enterprise=True`
  (google-genai 2.34's name for Vertex AI mode; `vertexai` is the legacy alias), explicit project and location, so an API key left
  in the process environment is ignored by the SDK (verified in `google/genai/_api_client.py`).
- Location `global` for `gemini-3.5-flash`: no per-model availability table in Google's documentation confirmed a regional endpoint,
  so the global endpoint is used (also the cheaper price row). The gcloud default region `us-central1` remains for Cloud Run.
- Settings: `GOOGLE_CLOUD_PROJECT`, `GOOGLE_CLOUD_LOCATION`, `LLM_MODEL` must be set together or not at all (half-filled = startup
  error). `LLM_PROVIDER` accepts only `vertex-ai`.
- Configuration completeness and credentials are separate. At startup `app/llm/credentials.py` checks locally (no Vertex AI call)
  whether ADC can be found: `not-checked` / `found` / `missing`. AI components are enabled only when complete AND found. "Found" is
  never reported as "valid": expiry, revocation, missing IAM role or a disabled API show up only on the first real call.
  `/v1/info` adds `llmConfigComplete` and `llmCredentials`; `llmConfigured` (read by .NET health) now means complete AND found.
- Timeout and retries: `HttpOptions.timeout=45000` ms per attempt; `HttpRetryOptions.attempts=3` (google-genai counts the original
  request, so 2 retries) on 429/5xx. Worst case 3 x 45 s + ~14 s backoff stays inside the 240 s agent timeout.
  *Superseded in mechanism by D-039:* the SDK now makes one attempt per request and the same 3 attempts run in
  `attempt_call`, so each attempt is visible to the usage ledger.
  `LLM_TIMEOUT_SECONDS` existed before but was never applied.
- Model fallback list empty (no daily cap on Vertex AI; a silent model switch makes runs harder to compare). The mechanism stays.
- Errors are recorded as type plus HTTP status (`ClientError 403`), never message text. Credential failures (RefreshError,
  DefaultCredentialsError, 401/403) get their own note saying it is a service configuration problem.
- Credentials: local = the developer's `gcloud auth application-default login`; Cloud Run (later) = attached service account with
  `roles/aiplatform.user`, no key files. Nothing credential-related reaches .NET or the browser.

## D-039 AI cost controls: per-operation thinking, usage ledger, run cap — Accepted (user, 2026-11-26)
- Measured (Gate 3b): at the model default (MEDIUM) a trivial prompt used 98 thinking tokens for a 1-token answer. Thinking is billed
  as output and counts against `max_output_tokens` (Google docs). One model is kept; settings differ per operation.
- `thinking_level` per operation (`LLM_THINKING_*`): extraction `low`, profile parsing / plan wording / OCR `minimal`, search `low`;
  empty = model default. Validated at startup (unknown value = startup error). `thinking_budget` is never sent (deprecated for
  Gemini 3+; combining both is a 400) — enforced by tests. Extraction LOW is provisional until the Gate 3c-a A/B check.
- `max_output_tokens`: extraction 8192, profile 1024, planning 1024, OCR 4096, search 2048. A reply with finish_reason MAX_TOKENS
  raises `OutputTruncatedError`: recorded as truncated (billed), never parsed, never sent to the schema repair, not retried.
- Usage ledger per run (`app/llm/usage.py`), shared by extraction, profile parsing, planning, OCR and grounded search (OCR and search
  were not tracked before; thinking tokens were not counted before). Each attempt records prompt, output, thinking, tool-use and
  cached tokens, model, outcome and estimated cost. Estimates err high: tool-use and cached tokens priced as normal input; failed,
  timed-out or cancelled attempts recorded as "possibly billed" with unknown tokens at that attempt's worst case.
- Retries moved from google-genai into `attempt_call` (SDK `attempts=1`) so no attempt is invisible; still 3 attempts in total on
  429/5xx/timeouts with exponential backoff.
- Run cap `LLM_MAX_RUN_COST_USD` (default $0.75): before every attempt, spend so far + open reservations + that attempt's worst case
  (pessimistic 2.5 chars/token input, full `max_output_tokens` output, image/grounding allowances) must stay within the cap, else the
  call is not sent (`RunBudgetExceededError`); extraction and search add honest notes.
- Prices are settings (`LLM_PRICE_INPUT_PER_MILLION` 1.50, `LLM_PRICE_OUTPUT_PER_MILLION` 9.00, Standard PayGo, global),
  confirmed via search results of the pricing page, 2026-11-26 (direct check of the live page pending, user). Non-global endpoints
  cost about 10% more, so `global` is kept.
- First deployment uses extraction thinking MEDIUM (user, 2026-11-26) until the Gate 3c-a A/B check has run; the other
  operations stay MINIMAL/LOW.
- Evaluation A/B (`--suite extraction-ab`): all thinking levels share ONE ledger whose cap is the total for the comparison
  (`--total-cap`, default $0.60, at most $1.00); levels alternate per document; the first refused call stops the comparison.
  The scorer also checks AND/OR grouping (pairs of matched conditions must be in the same OR group exactly when gold says so).
- Observability without a schema change: one JSON log line per attempt (logger `raah.ai_usage`, counts only — no prompt, document
  text, quotes, URLs or student values; enforced by a test) and one `ai_usage` step per run in the trace shown on the Agent Execution
  screen. Evaluation reports add per-case attempts, repair rate and the ledger summary (needed for Gate 3c-a).
- Model lifecycle (Vertex AI model-versions page, read 2026-11-26): `gemini-3.5-flash` released 2026-05-19, retirement
  "May 19, 2027 or later", no replacement listed. Standard PayGo locations for it: `global`, `us`, `eu`.

## D-040 Next-generation programme: incremental gates over the existing system — Accepted (2026-12-12)
- Problem: a broad "next generation" brief (context layer, knowledge management, provenance, freshness, reliability) could invite a
  rewrite. The Phase-1 audit (`docs/ARCHITECTURE_AUDIT.md`) found most of the brief already implemented; gaps are specific (F-1 … F-12).
- Selected: gated plan in `docs/IMPLEMENTATION_ROADMAP.md`; each gate is tested, documented and approved before the next.
- Documentation: decisions stay in this file (the brief's `ARCHITECTURE_DECISIONS.md` would duplicate it); progress stays in
  `memory.md` (instead of a separate `IMPLEMENTATION_PROGRESS.md`); `docs/ROADMAP.md` keeps the MVP history.

## D-041 Vector retrieval stays deferred (confirms D-011) — Accepted (2026-12-12)
- Measured scale: 42 sources, at most 8 documents read per run, evidence matched verbatim; no retrieval miss has been observed.
- Revisit when evaluation shows misses caused by document selection, or the verified corpus per field exceeds what deterministic
  selection can cover (order of 200 documents). Retrieval never counts as verification either way.

## D-042 Durable runs via a SQL Server lease worker (not Cloud Tasks / Pub/Sub) — Proposed (2026-12-12, awaiting approval)
- Problem (F-5): in-memory queue forces one web instance and fails runs on every restart.
- Proposal: workers claim queued `AgentExecutions` rows with an atomic UPDATE that sets `LeaseExpiresAt` (column exists, unused),
  renew it while streaming, and treat an expired lease as abandoned (still marked Failed, never silently re-run — paid calls).
- Alternatives: Cloud Tasks (new service, IAM, an HTTP handler, cost; adds a dependency for a few runs a day), Pub/Sub (same plus
  ordering concerns). SQL Server already holds run state, so the lease adds no infrastructure.

## D-047 Gemini Developer API key with a daily request limit — Accepted (user, 2026-12-12)
- Why: the Vertex AI credit expired; every Gemini call in the run of 2026-12-12 failed with 403, so no document was extracted
  and the run showed no results. The user has a working Gemini API key with a limit of 20 requests a day.
- Selected: `LLM_PROVIDER=gemini-api` beside `vertex-ai` (D-032 stays available). The key is `GEMINI_API_KEY` in
  `ai-service/.env`, read only through settings (`SecretStr`), passed to google-genai/ADK with enterprise mode explicitly off,
  so stray `GOOGLE_GENAI_USE_VERTEXAI`/project variables cannot switch the backend. ADC is not probed for this provider.
- `LLM_DAILY_REQUEST_LIMIT` (0 = off; 20 locally): checked in `attempt_call` before every attempt, retries included, so it
  covers extraction, profile parsing, OCR, search and planning. Over the limit -> `QuotaExhaustedError`, nothing sent; the run
  reports documents not read "because the AI usage limit was reached". The count is kept in `ai-service/.runtime/` (git-ignored)
  so restarts do not reset it. Day boundary 00:00 UTC-8 (Google resets free-tier quotas at midnight Pacific; Windows Python has
  no tz database and no package was added) - during US daylight saving our day starts an hour late, never early.
- Budget: a full run uses about 1 + up to 8 extraction calls (search and AI plan wording off), so 20 a day is about two full
  runs; runs answered from reused recent readings (D-046) use far fewer.
- Privacy: on the free tier Google may use prompts and replies to improve its products (Gemini API terms). Only the minimal,
  name- and email-free profile fields and official page text are sent (unchanged), but the student consent text, which names
  Vertex AI, should be reviewed before real students use this configuration.
- Test change: `test_no_api_key_setting_exists` (D-032) was replaced by a test that `gemini_api_key` is the only model key
  setting and Vertex AI never uses it.

## D-046 Reuse the newest reading of every recent cycle, chosen from the tables — Accepted (user, 2026-12-12; Gate 2d)
- Problem (F-2): runs offered the AI service only the records of the single latest successful run, so a student whose field
  differed from the previous run's paid again to read pages verified the day before.
- Selected: `RunProcessor.RecentVerifiedRecordsAsync` picks cycles from the tables (`EligibilityEvaluations` joined to runs and
  cycles: successful runs within the 90-day lookback, cycle not Rejected), keeps the newest reading per cycle, newest first, at most
  50 (the AI service's limit), and sends each as the exact record its run produced. The AI service still applies the 7-day freshness
  policy per source, relevance to the student's goal and the "named university must be covered" rule (D-024) before reusing anything.
- Why not rebuild records from the normalized rows: while a revision is pending (D-045) the rows keep the original facts, so a
  rebuilt record could be outdated; the stored record is also exactly what was verified. Records contain no student data
  (checked by a test); records from other students' runs were already shared this way and are public opportunity data.
- Effect to watch: with more recent records available, a run skips research entirely more often (D-024 conditions unchanged).
- No schema, API or AI-contract change. Limits: the cap of 50 takes the newest cycles; rows for 90 days are grouped in memory
  (small today; revisit with a SQL-side "latest per cycle" query if evaluations grow large).

## D-045 Changed official details become reviewable revisions, never overwrites — Accepted (user, 2026-12-12; Gate 2c)
- Problem (F-1, F-9): a re-read page with different requirements under an existing cycle label was discarded silently while the
  student saw the new values; evidence rows had no verification time or prompt version.
- Selected: compare facts (not wording) with `CycleFacts`; keep differing readings in `CycleRevisions` (unique per cycle +
  fingerprint, PendingReview / Accepted / Rejected); flag Verified -> NeedsReview with the reason in the conflicts; add a note to
  the student's report. `ExtractedEvidence.VerifiedAt` and `PromptVersion` added; the AI service sends `extractionPromptVersion`
  (optional, so stored reports without it still load).
- Alternatives: overwrite the cycle (rejected: loses verified history, violates "never overwritten"); compare raw JSON (rejected:
  every rephrasing would be a "change"); a new cycle per reading (rejected: the intake is the same; duplicates for students).
- `FirstSeenInExecutionId` is deliberately not a foreign key: runs are deleted with their owner's account, knowledge is not.
- Migration `CycleRevisionsAndEvidenceProvenance` (additive: 1 table, 2 nullable columns). Rollback: `dotnet ef database update
  ProfileTargetInstitution` drops only the new table and columns (revision rows and the two new evidence values are lost; nothing
  else changes). Applied to `RaahAi` 2026-12-12, verified with sqlcmd; existing rows unchanged (17 cycles, 182 evidence, 25 runs).
- Not built: reviewing revisions (screen/API, `opportunities.review` permission exists) and applying an accepted revision.

## D-044 Intake status judged at viewing time; one freshness owner — Accepted (user, 2026-12-12; Gate 2b)
- Problem (F-4): an intake opening in the future was shown as open with "N days left"; .NET held its own 7-day copy of the
  freshness policy (`RunProcessor.CacheWindow`).
- Intake status: `Display.IntakeStatus` in the client is the only place that decides Upcoming / Open / Closed / Unknown, from the
  official dates and verification status on the day the result is viewed. Computing it in the AI service would freeze it at run
  time, so an old report would keep saying "Open". Open needs a stated closing date not yet passed; no dates = Unknown (never
  assumed open); Expired or a passed closing date = Closed. The eligibility engine's own "closed = NotEligible" rule (D-034) is
  unchanged and is judged at run time, which is correct for a decision recorded with the run.
- Freshness: only `education-context/operational/policies.yaml` defines it. .NET sends records from a 90-day lookback
  (`CachedRecordsLookback`, the highest value the policy schema allows) and the AI service drops anything outside the policy, as it
  already did per source. Same records are reused as before; a Python test keeps the lookback >= the schema maximum.
- No schema, API or contract change.

## D-043 Education Context Layer lives in the AI service as validated YAML — Accepted (user, 2026-12-12; implemented Gate 2a)
- See `docs/IMPLEMENTATION_ROADMAP.md` → Gate 2a design. Reviewed, version-controlled meaning (terminology, fields, geography,
  operational policies) moves out of code; runtime opportunity data stays in SQL Server. No invented content.
- Implemented: `ai-service/education-context/` (7 files), `app/context/` (models, loader, validator CLI). Snapshot tests prove the
  moved values equal the old constants; eligibility evaluation unchanged (63 cases, 0 false-eligible). PyYAML pinned directly
  (`>=6.0.2,<7.0`, already present via google-adk). GB district list stays `draft` until checked against the official list.
- Location: inside `ai-service/` (not the repository root) because the AI service owns these rules and its image is built from
  `ai-service/`.
