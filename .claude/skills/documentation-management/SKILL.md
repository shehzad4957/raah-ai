---
name: documentation-management
description: Use when updating Raah AI CLAUDE.md, memory.md, docs/*.md or README after implementation changes, decisions, or at the end of a phase.
---

# Documentation management (Raah AI)

## Purpose
Docs that match the code exactly and stay in their designated files.

## When to use
Same change as any code/architecture change; end of every gate.

## Required context
The change being documented and the current doc files. File ownership:
- `CLAUDE.md` — rules and conventions only (no progress).
- `memory.md` — short current state, decisions pointer, known bugs, pending, run commands.
- `docs/ROADMAP.md` — phases, completed/remaining, blockers, acceptance criteria.
- `docs/API.md` — implemented-and-tested endpoints (planned ones in the Planned table).
- `docs/DATABASE.md` — tables + migration history. `docs/DECISIONS.md` — one entry per decision.
- `docs/ARCHITECTURE.md`, `AI_ARCHITECTURE.md`, `SECURITY.md`, `TESTING.md`, `CLOUD_USAGE.md` — their topics.

## Rules
- Never document unimplemented behaviour as implemented; mark "Planned" explicitly.
- Never put secrets, personal data or real user records in docs.
- Do not copy large sections between files; link instead.
- Docs/code conflict → investigate and report, do not silently choose.
- Cloud usage evidence only from real resources.

## Workflow
1. Identify affected files from the table above. 2. Edit minimally. 3. Update ROADMAP status + memory.md at gate end. 4. Re-read for stale statements.

## Validation checklist
- [ ] Every "implemented" claim verified by a test or command run this session
- [ ] memory.md under ~60 lines
- [ ] New decision recorded in DECISIONS.md

## Common mistakes
Updating ROADMAP but not memory.md; documenting planned endpoints in the Implemented section; turning memory.md into a changelog.
