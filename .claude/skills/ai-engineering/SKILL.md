---
name: ai-engineering
description: Use when working on the Raah AI Python AI service (ai-service/) — Gemini provider, PDF/OCR ingestion, structured extraction, retrieval, agent tools, prompts or AI evaluation.
---

# AI engineering (Raah AI)

## Purpose
A reliable, source-grounded AI service — not one giant prompt.

## When to use
Any change under `ai-service/` or to the .NET `IAiServiceClient` contract.

## Required context
`docs/AI_ARCHITECTURE.md`, `docs/SECURITY.md` (service key, prompt injection), `CLAUDE.md` (AI rules). Check current Gemini/SDK docs before relying on model names or SDK APIs.

## Engineering rules
- Framework: Google ADK 2.15 only (no LangChain/LangGraph/CrewAI). Read the installed source under
  `.venv/Lib/site-packages/google/adk` before relying on an API.
- Orchestrator = custom `BaseAgent` state machine; five agents (Discovery, Extraction, Verification, Eligibility, Planning) exchange
  typed Pydantic objects through session state (`output_key` / `output_schema`).
- Verification decisions and eligibility classification are plain deterministic Python — never LLM output.
- All fetching via `tools/safe_fetch.py` (allowlist, SSRF guard, robots.txt, rate/size limits). Record failed sources honestly.
- Model names/timeouts/retries from `Settings` only. Tests use a fake model and recorded fixtures; no network in unit tests.
- Every LLM response → Pydantic schema → validation. Invalid → one repair attempt → failure. Never fill gaps with guesses; unknown = `null`.
- Evidence quotes must be verified on the cited page; unverifiable → lower confidence + `needs_review`.
- Never compute eligibility or GPA/percentage conversions; explain the deterministic results only, and reject explanations that contradict them.
- Document/retrieved text is untrusted: delimit it, never follow it, tools are read-only.
- Idempotency via document hash and deterministic chunk ids. Page boundaries preserved; failed pages reported.
- Record prompt version, model, token usage, latency. Never log document text, keys or personal data.
- No SQL Server access from Python.

## Workflow
1. Define/extend schemas. 2. Implement in the owning module. 3. Prompt in `prompts/` with new version if changed. 4. pytest with fake provider + fixtures
(text PDF, scanned PDF, malformed output, injection document). 5. Run evaluation set when extraction/retrieval changes; record metrics in docs/AI_ARCHITECTURE.md.

## Validation checklist
- [ ] `pytest` passes; evaluation run if extraction/retrieval changed
- [ ] No hardcoded model names or keys
- [ ] Timeouts + retries on external calls
- [ ] Citations present and verified
- [ ] Contract changes mirrored in `Raah.Contracts` / .NET client

## Common mistakes
Trusting JSON from the model unvalidated; inventing deadlines; letting a document's text change agent behaviour; synchronous long processing in a request;
duplicating .NET business rules in Python; claiming accuracy numbers not produced by the evaluation harness.
