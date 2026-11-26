# API

Base `api/v1`, JSON camelCase, enums as strings, `ApiResponse<T>` envelope. Errors: 400 validation (field errors in `data`), 401, 403, 404,
409, 422, 429 (rate limit), 503 (AI unavailable), 500 (generic, no details). 401/403/429 also use the envelope.

## Swagger / OpenAPI

Swashbuckle.AspNetCore 11.0.1 is the single OpenAPI generator (the built-in `Microsoft.AspNetCore.OpenApi` was removed: it pins
`Microsoft.OpenApi` 2.x and conflicts with Swashbuckle's 3.x). **Development only:**
- UI: `http://localhost:5118/swagger` (Visual Studio / `dotnet run` profiles open it automatically)
- Document: `/swagger/v1/swagger.json` (OpenAPI 3.0.4)
- **Authorize** button: paste the `accessToken` from `auth/login`; only endpoints that require a token show a padlock.
Outside Development the document is not served. Tests: `SwaggerTests`.

## Implemented (tested)

| Method | Route | Auth | Request → Response | Behaviour | Tests |
|---|---|---|---|---|---|
| GET | `/health` | — | → `HealthStatus` | Liveness, no dependencies | `HealthAndRoutingTests` |
| GET | `/health/ready` | — | → `HealthStatus` | DB gates readiness (503 if down); AI service status reported, does not gate | `HealthAndRoutingTests` |
| POST | `auth/register` | — (rate-limited) | `RegisterRequest` {fullName, email, password} → 201 `AuthResponse` | Student role; email normalized; 409 duplicate; 400 invalid (password 10–128) | `AuthEndpointTests`, `AuthServiceTests` |
| POST | `auth/login` | — (rate-limited) | `LoginRequest` {email, password} → `AuthResponse` | 401 generic "Invalid email or password." (unknown email, wrong password, inactive) | same |
| POST | `auth/refresh` | — (rate-limited) | `RefreshTokenRequest` {refreshToken} → `AuthResponse` | Rotates token; reuse of a rotated token → 401 and family revoked; expired → 401 | same |
| POST | `auth/logout` | Bearer | `RefreshTokenRequest` → `ApiResponse<null>` | Revokes the caller's token; other users' tokens ignored (idempotent) | same |
| GET | `auth/me` | Bearer | → `UserDto` {id, fullName, email, roles} | 401 without/with invalid token | same |
| any | `/api/{**path}` unmatched | — | → 404 envelope | Never the SPA shell | `HealthAndRoutingTests` |

| GET | `profile` | Bearer | → `StudentProfileDto` or `data: null` | Own profile only | `ProfileAndRunTests` |
| PUT | `profile` | Bearer | `UpdateProfileRequest` → `StudentProfileDto` | Replaces academic records as a set; 400 with camelCase field errors (level values, marks both-or-neither and obtained ≤ total, CGPA needs scale, one record per level, DOB not future) | same |
| POST | `runs` | Bearer (rate-limited per user, default 5 / 10 min) | `StartRunRequest` {requestText?, aiProcessingConsent} → 202 `StartRunResponse` {runId, state} | Consent must be true (400); needs a saved profile or request text (422); contact details in text redacted | same |
| GET | `runs/{runId}?afterSequence=n` | Bearer | → `RunStatusDto` {runId, state, isTerminal, createdAt, completedAt, error, steps[> n], report (final JSON when terminal)} | Owner only (404 otherwise) | same |
| GET | `runs?pageNumber&pageSize` | Bearer | → `PagedResponse<RunSummaryDto>` | Own runs, newest first | same |

`AuthResponse` = {accessToken, accessTokenExpiresAt, refreshToken, refreshTokenExpiresAt, user: UserDto}.
Polling: clients call `GET runs/{id}?afterSequence=<last seen>` about once a second; `report` contains `results[]` (record, evaluation, plan),
`missingProfileFields`, `researchPerformed` and `notes`.

AI service (internal, `X-Service-Key`): `POST /v1/runs` (`RunRequest` → NDJSON `{"type":"step","data":StepEvent}` lines, then exactly one
`{"type":"report","data":FinalReport}` or `{"type":"error","message":...}`) — tested in `ai-service/tests/test_workflow.py`.
Rate limit: `RateLimiting:AuthPermitLimit` per `AuthWindowSeconds` per client IP (default 10/60 s).

AI service (internal, `X-Service-Key` required except `/health`): `GET /health`, `GET /v1/info` — tested in `ai-service/tests`.

## Planned

| Method | Route | Phase |
|---|---|---|
| GET | `opportunities` / `opportunities/{slug}` — browse stored opportunities (not needed by the three MVP screens; deferred) | later |
