# Architecture

Status: **Implemented through Phase 9 (2026-11-23)** — backend, AI service, orchestration, persistence and run API work end to end;
the Blazor UI (Phase 10) is next. The diagrams below describe the implemented flow.

## System overview

```mermaid
flowchart LR
    B[Blazor WASM<br/>3 screens] -- JSON --> API[ASP.NET Core API ✅]
    API -- EF Core --> SQL[(SQL Server ✅)]
    API -- HTTP + X-Service-Key ✅ --> AI[AI service FastAPI ✅<br/>ADK orchestrator]
    AI --> G[Gemini API<br/>+ Google Search grounding]
    AI -- safe_fetch --> W[Official sites<br/>hec.gov.pk, gbeef.org.pk, ...]
```

## Responsibilities

| Component | Owns | Must not |
|---|---|---|
| Raah.Client | Input form, execution timeline, results UI | Call AI service / DB, hold rules |
| Raah.Api | HTTP surface, validation, error mapping, run start, event relay | Business logic in controllers |
| Raah.Application | Run lifecycle, persistence orchestration, read models | Know EF/HTTP details |
| Raah.Domain | Entities and invariants for runs, opportunities, cycles, sources, evidence, evaluations, plans | Eligibility rules (those live in Python) |
| Raah.Infrastructure | EF Core, AI service client, run worker | Business rules |
| AI service | Orchestrator + 5 agents, tools, verification checks, eligibility engine, planning | Access SQL Server, certify genuineness via LLM |

## Run lifecycle

```mermaid
sequenceDiagram
    participant C as Client
    participant A as .NET API
    participant D as SQL Server
    participant W as Run worker (.NET)
    participant P as AI service
    C->>A: POST /api/v1/runs {request text, structured profile, consent} + Bearer token
    A->>A: authenticate, validate, require consent
    A->>D: AgentExecution(REQUEST_RECEIVED)
    A-->>C: 202 {runId}
    W->>P: POST /v1/runs (stream) with profile + newest recent reading of each cycle (D-046)
    loop event stream (NDJSON)
        P-->>W: StepEvent {state, agent, tool, summary, status, duration, sources}
        W->>D: AgentExecutionStep
    end
    P-->>W: FinalReport (opportunities, verification, evaluations, plans)
    W->>D: persist sources, evidence, cycles, evaluations, plans; run COMPLETED / NEEDS_HUMAN_REVIEW / FAILED
    C->>A: GET /api/v1/runs/{id}?afterStep=n (poll ~1 s)
    A-->>C: state + new steps (+ report when complete)
```

Why polling: durable (steps are in the DB), works through any proxy, trivial to test. SSE to the browser can replace it later
behind the same endpoint contract.

## Orchestrator workflow states

`REQUEST_RECEIVED → PROFILE_VALIDATION → [NEEDS_INFO] → DISCOVERY_RUNNING → EXTRACTION_RUNNING → VERIFICATION_RUNNING →
ELIGIBILITY_RUNNING → PLANNING_RUNNING → COMPLETED | NEEDS_HUMAN_REVIEW | FAILED`

- Deterministic planning: if cached verified records for the in-scope sources were checked within the freshness window, skip
  Discovery/Extraction and record the reason as a step.
- Per-source failure isolation: one failed source is recorded and the run continues; FAILED only when no source could be processed.
- `NEEDS_HUMAN_REVIEW` when results exist but any recommended opportunity has unresolved verification issues.

Details: `docs/AI_ARCHITECTURE.md`.

## Failure handling

- AI service unreachable → run FAILED with a clear step; API stays healthy (readiness reports AI status separately ✅).
- Site unavailable / robots-disallowed → recorded as a failed source step, never reported as searched successfully.
- Invalid LLM output → one repair attempt, then the item is marked failed (no guessed values).
- Worker restart → runs stuck in a running state beyond their lease are marked FAILED with reason (no silent retry of paid calls).

## Scalability

Stateless API and AI service (Cloud Run). Run worker is a hosted service in the API process for the MVP; replaceable by Cloud Tasks.
