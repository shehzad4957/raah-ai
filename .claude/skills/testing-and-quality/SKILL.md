---
name: testing-and-quality
description: Use when writing or running Raah AI tests (xUnit, bUnit, pytest, AI evaluation) or verifying a phase/gate before reporting it complete.
---

# Testing and quality (Raah AI)

## Purpose
Prove behaviour with executed tests; never claim verification that did not happen.

## When to use
Every feature change, every bug fix, and every end-of-gate report.

## Required context
`docs/TESTING.md` (projects, mandatory eligibility cases, commands, known failures).

## Engineering rules
- New business behaviour → new tests. Bug fix → regression test first.
- Eligibility engine changes require the full case matrix in TESTING.md to pass.
- Integration tests use `RaahAi_Test` only. AI tests use the fake provider; no network in unit tests.
- Never edit existing assertions to make tests pass without user approval. Never skip/ignore failing tests silently.
- Report actual command output including warnings and failures.

## Workflow
1. Write/extend tests alongside code. 2. `dotnet build Raah.slnx` → `dotnet test Raah.slnx`. 3. `ai-service: .venv\Scripts\python -m pytest`.
4. If files are locked by a running VS/IIS Express, use `--artifacts-path` to a scratch dir; never stop the user's processes. 5. Update TESTING.md known failures.

## Validation checklist
- [ ] All relevant suites executed in this session
- [ ] Results quoted (passed/failed/skipped counts)
- [ ] Known failures documented

## Common mistakes
Testing only the happy path; mocking the thing under test; asserting on log text; network-dependent tests; marking a phase done after only building.
