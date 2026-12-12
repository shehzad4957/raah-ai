# RAAH AI — Agentic Education Opportunity Navigator

RAAH AI (*raah* means "the path") helps students move from secondary school to higher education. A student describes
their background, and a team of AI agents researches **official** scholarship and admission sources, extracts the
requirements, verifies them against the source text, evaluates eligibility with a **deterministic rule engine**, and
returns evidence-backed recommendations with an application checklist.

Built for the **Google DevFest Pakistan Buildathon**. Initial scope: scholarships and undergraduate admissions relevant to
students from Gilgit-Baltistan, Pakistan.

> RAAH AI gives guidance, not admission decisions. It never submits applications — students apply through the official
> channels it links to.

---

## The problem

Students finishing Intermediate (FSc/HSSC) in Gilgit-Baltistan find opportunity information scattered across separate
official websites, notices and scanned PDFs. Eligibility rules (marks percentages, domicile, age, income ceilings, degree
restrictions) are easy to misread, deadlines change every intake, and general-purpose chatbots will confidently invent
requirements or links that do not exist.

RAAH AI's design principles respond to that directly:

- **Official sources only.** Pages are fetched only from an allowlist of official domains.
- **Evidence for every claim.** Each extracted requirement carries the source URL, title, quoted passage and retrieval time.
- **Unknown stays unknown.** Missing information is shown as missing — never guessed.
- **The LLM never decides eligibility.** Gemini is used for language tasks (parsing, extraction, wording); eligibility is
  computed by plain, unit-tested Python.
- **Demo data is labelled.** Fixture data is never presented as live, verified data.

## Key features

- **Multi-agent pipeline** — one orchestrator (Google ADK custom `BaseAgent`, explicit state machine) coordinating five
  agents: Discovery, Extraction, Verification, Eligibility and Planning. Agents exchange typed Pydantic objects.
- **Safe fetching** — domain allowlist, robots.txt, SSRF protection (private/metadata IPs refused, redirects re-validated),
  per-host rate limit and size limits.
- **Document extraction** — HTML text extraction, PDF text via PyMuPDF, and Gemini OCR for scanned pages.
- **Source verification** — quoted passages are matched against the fetched source; fabricated quotes, expired cycles,
  stale data and cross-source conflicts are flagged.
- **Deterministic eligibility engine** — percentages from marks, CGPA, age on the closing date, domicile, income, degree,
  nested AND/OR requirement groups, and explicit "missing information" outcomes.
- **Application planning** — evidence-linked checklist of official tasks, deadlines and documents.
- **Live execution view** — the web app shows real backend agent steps as they are persisted (no simulated progress).
- **Prompt-injection hardening** — fetched content is fenced as untrusted data and cannot trigger tools.
- **Cost controls** — per-run caps on LLM calls and estimated spend.
- **Accounts and privacy** — custom JWT auth with refresh-token rotation, owner-only data access, explicit AI-processing
  consent, and redaction of contact details before anything reaches the model.

## Technology stack

| Layer | Technology |
|---|---|
| AI agent service | Python 3.13, FastAPI, Pydantic v2, Google ADK 2.15, Gemini (Vertex AI), PyMuPDF, BeautifulSoup 4, HTTPX |
| Backend API | ASP.NET Core Web API on .NET 10, Clean Architecture, EF Core 10, custom JWT authentication, Swagger (dev) |
| Frontend | Blazor WebAssembly, hosted by the API |
| Database | SQL Server 2022 (Express locally) |
| Testing | pytest, xUnit, bUnit, integration tests against a real SQL Server test database |
| Deployment | Docker, Google Cloud Run, Cloud SQL, Secret Manager |

## Architecture

```mermaid
flowchart LR
    B[Blazor WASM client] -- JSON / JWT --> API[ASP.NET Core API]
    API -- EF Core --> SQL[(SQL Server)]
    API -- HTTP + service key --> AI[AI service · FastAPI<br/>ADK orchestrator + 5 agents]
    AI --> G[Gemini on Vertex AI]
    AI -- safe_fetch --> W[Official websites<br/>allowlisted domains]
```

**Responsibilities**

- **Browser** talks only to the .NET API — never to the AI service, Gemini or the database.
- **.NET backend** owns persistence (profiles, runs, steps, opportunities, sources, evidence, evaluations, plans), the public
  HTTP API, starting runs and relaying their events.
- **Python AI service** owns the agents, orchestration, tools, verification checks, the eligibility engine and planning.
  It has no database access.

**Run lifecycle:** the client starts a run (`POST /api/v1/runs`) → the API stores it and returns `202` → a background
worker streams the run from the AI service as NDJSON step events and persists each step → the client polls
`GET /api/v1/runs/{id}` for new steps and, when finished, the final report.

Workflow states: `PROFILE_VALIDATION → DISCOVERY → EXTRACTION → VERIFICATION → ELIGIBILITY → PLANNING →
COMPLETED | NEEDS_HUMAN_REVIEW | FAILED`. A failed source is recorded and the run continues.

More detail: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and [docs/AI_ARCHITECTURE.md](docs/AI_ARCHITECTURE.md).

## Project structure

```
├── ai-service/                 Python AI service
│   ├── app/
│   │   ├── agents/             orchestrator + discovery, extraction, verification, eligibility, planning
│   │   ├── eligibility/        deterministic eligibility engine
│   │   ├── verification/       deterministic verification checks
│   │   ├── tools/              safe_fetch, HTML/PDF text, OCR
│   │   ├── schemas/            Pydantic contracts
│   │   ├── sources/            official-source allowlist
│   │   ├── workflow/           ADK runner, NDJSON events
│   │   └── evaluation/         evaluation harness
│   ├── prompts/                versioned prompt files
│   ├── evaluation/datasets/    labelled evaluation dataset
│   └── tests/                  pytest suite (fake model, no network)
├── src/
│   ├── Raah.Api/               controllers, auth, hosting of the Blazor client
│   ├── Raah.Application/       services and use cases
│   ├── Raah.Domain/            entities and enums
│   ├── Raah.Infrastructure/    EF Core, migrations, AI service client, run worker
│   ├── Raah.Contracts/         request/response DTOs
│   └── Raah.Client/            Blazor WebAssembly frontend
├── tests/                      .NET test projects (Domain, Application, Client/bUnit, API integration)
├── deploy/                     Cloud Run service definitions and deploy scripts
├── docs/                       architecture, API, database, security, testing, decisions, roadmap
├── Dockerfile                  web image (API + Blazor client)
└── Dockerfile.migrate          EF Core migration runner image
```

## Requirements

- Windows, macOS or Linux (development has been done on Windows 11)
- [.NET 10 SDK](https://dotnet.microsoft.com/download)
- Python 3.13
- SQL Server 2022 (Express is sufficient) — the default configuration uses the local instance `.` with Windows authentication
- `dotnet-ef` tool for migrations: `dotnet tool install --global dotnet-ef`
- Optional, for AI features: a Google Cloud project with Vertex AI enabled and the
  [gcloud CLI](https://cloud.google.com/sdk/docs/install)

## Local setup

### 1. Clone

```bash
git clone https://github.com/shehzad4957/raah-ai.git
cd raah-ai
```

### 2. AI service

```powershell
cd ai-service
python -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[dev]"
copy .env.example .env
```

Edit `ai-service/.env`:

- `SERVICE_API_KEY` — a random secret of **at least 32 characters** (the service refuses to start otherwise).
- To enable Gemini: set `GOOGLE_CLOUD_PROJECT`, `GOOGLE_CLOUD_LOCATION` and `LLM_MODEL` together, then run
  `gcloud auth application-default login`. Authentication uses Application Default Credentials — there is no API key.
  Leave all three empty to run without AI features (LLM steps are recorded as skipped).

### 3. Backend secrets

Secrets are kept in .NET user-secrets, never in `appsettings*.json`:

```powershell
dotnet user-secrets --project src/Raah.Api set "Jwt:SigningKey" "<random secret, at least 32 characters>"
dotnet user-secrets --project src/Raah.Api set "AiService:ApiKey" "<same value as SERVICE_API_KEY>"
```

The development connection string in `src/Raah.Api/appsettings.Development.json` points to database `RaahAi` on the local
SQL Server instance with Windows authentication. Override `ConnectionStrings:Default` in user-secrets if yours differs.

### 4. Database

Schema changes are managed only through EF Core migrations:

```powershell
dotnet ef database update --project src/Raah.Infrastructure --startup-project src/Raah.Api
```

## Running the application

Start the AI service and the API in two terminals:

```powershell
# Terminal 1 — AI service on http://localhost:8000
cd ai-service
.\.venv\Scripts\python -m uvicorn app.main:create_app --factory --port 8000

# Terminal 2 — API + Blazor client
dotnet run --project src/Raah.Api --launch-profile https
```

- Web app: https://localhost:7273
- Swagger UI (Development only): https://localhost:7273/swagger or http://localhost:5118/swagger
- Health checks: `/health` (liveness) and `/health/ready` (database readiness + AI service status)

## API overview

Base path `api/v1`. All responses use the `ApiResponse<T>` envelope `{ success, message, data }`.

| Method | Route | Auth | Purpose |
|---|---|---|---|
| POST | `auth/register` | — | Create a student account |
| POST | `auth/login` | — | Obtain access + refresh tokens |
| POST | `auth/refresh` | — | Rotate the refresh token |
| POST | `auth/logout` | Bearer | Revoke the refresh token |
| GET | `auth/me` | Bearer | Current user |
| GET / PUT | `profile` | Bearer | Read / replace the student's academic profile |
| POST | `runs` | Bearer | Start a navigator run (requires AI-processing consent) |
| GET | `runs/{runId}?afterSequence=n` | Bearer | Run state, new steps, and the final report |
| GET | `runs` | Bearer | Paged list of the user's runs |

Auth and run endpoints are rate-limited. Full details: [docs/API.md](docs/API.md).

## Testing

```powershell
# .NET — unit, bUnit and integration tests
dotnet test Raah.slnx

# Python — AI service (uses fake models and transports; no network, no real Google credentials)
cd ai-service
.\.venv\Scripts\python -m pytest
```

The API integration tests use a real SQL Server database named `RaahAi_Test`, which the test fixture resets on each run
(it is guarded so it can only target that name).

The evaluation harness measures extraction and eligibility quality against a labelled dataset:

```powershell
cd ai-service
.\.venv\Scripts\python -m app.evaluation.run --suite eligibility
.\.venv\Scripts\python -m app.evaluation.run --suite extraction --llm gold-replay
```

See [docs/TESTING.md](docs/TESTING.md) for suite coverage.

## Deployment

The project includes Dockerfiles and Google Cloud Run definitions (`deploy/`): the web image (API + Blazor client) is
public, the AI service uses internal ingress only, the database is Cloud SQL on a private IP, and all secrets come from
Secret Manager. See [docs/CLOUD_USAGE.md](docs/CLOUD_USAGE.md).

## Screenshots

_Screenshots will be added._

<!-- Example: ![Student input](docs/images/student-input.png) -->

## Future improvements

From the project roadmap ([docs/ROADMAP.md](docs/ROADMAP.md)):

- Browse endpoints for stored opportunities (`GET opportunities`, `GET opportunities/{slug}`)
- Expanding official-source coverage beyond Gilgit-Baltistan to the rest of Pakistan
- A pilot with students and counsellors

## Documentation

| Document | Contents |
|---|---|
| [ARCHITECTURE](docs/ARCHITECTURE.md) | System overview, run lifecycle, failure handling |
| [AI_ARCHITECTURE](docs/AI_ARCHITECTURE.md) | Agents, tools, prompts, evaluation |
| [API](docs/API.md) | Endpoints, status codes, contracts |
| [DATABASE](docs/DATABASE.md) | Schema and migrations |
| [SECURITY](docs/SECURITY.md) | Security and ethics controls |
| [TESTING](docs/TESTING.md) | Test suites and commands |
| [DECISIONS](docs/DECISIONS.md) | Architecture decision log |

## License

The code in this repository is released under the [MIT License](LICENSE).

**Third-party notice:** the AI service depends on [PyMuPDF](https://github.com/pymupdf/PyMuPDF), which is licensed under
**AGPL-3.0** (or a commercial license from Artifex). Distributing or hosting the AI service with PyMuPDF requires meeting
the AGPL-3.0 terms for that component.
