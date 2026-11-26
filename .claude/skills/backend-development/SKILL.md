---
name: backend-development
description: Use when adding or changing ASP.NET Core controllers, application services, repositories, DTOs, auth or permissions in the Raah AI .NET backend (src/Raah.*).
---

# Backend development (Raah AI)

## Purpose
Keep the .NET backend layered, thin at the edges, and consistent with the project's response contracts and custom auth.

## When to use
Any change under `src/Raah.Api`, `src/Raah.Application`, `src/Raah.Domain`, `src/Raah.Infrastructure`, `src/Raah.Contracts`.

## Required context
`CLAUDE.md` (Backend rules, API conventions), `docs/API.md`, `docs/DATABASE.md`, `docs/SECURITY.md`. Search for existing DTOs/services before creating new ones.

## Engineering rules
- Dependencies point inward: Api → Application → Domain; Infrastructure implements Application interfaces. Domain references nothing.
- Controllers: `[ApiController]`, `api/v1/...` route, inherit `BaseApiController`, call one application service method, return `ApiResponse<T>`/`PagedResponse<T>`.
- Business rules live in Application/Domain services. Eligibility rules are NOT implemented in .NET — they live only in
  `ai-service/app/eligibility/`; .NET persists and serves evaluations.
- .NET persists what the AI service streams (run steps, sources, evidence, cycles, evaluations, plans); it never calls Gemini.
- Auth: custom JWT (`AuthService`, `JwtTokenService`, `Pbkdf2PasswordHasher`), no ASP.NET Core Identity. User id from
  `ICurrentUser` claims only; owner-only data returns 404 when not owned. Auth endpoints use the `auth` rate-limit policy.
- Every I/O method is async and takes `CancellationToken`.
- Throw typed application exceptions (`NotFoundException`, `ValidationException`, `ConflictException`, `BusinessRuleException`); middleware maps them. Never swallow.
- EF Core by default; projections (`Select`) for reads, `AsNoTracking` for queries, no N+1. Dapper only with a recorded decision.

## Workflow
1. Read the relevant docs and existing code. 2. Define/extend DTOs in `Raah.Contracts`. 3. Domain changes + tests. 4. Application service + tests with fakes.
5. Infrastructure (repository/EF config; migration via database-development skill). 6. Thin controller. 7. Integration test. 8. Update `docs/API.md`.

## Validation checklist
- [ ] `dotnet build` clean, no new warnings
- [ ] Unit + integration tests pass (real output reported)
- [ ] Correct status codes for success, validation, 401/403/404/409
- [ ] No secrets, no business logic in controller, no duplicated DTO
- [ ] docs/API.md updated only for tested endpoints

## Common mistakes
Returning 200 with `Success=false`; reading userId from the body; DbContext in controllers; new response wrappers; forgetting `CancellationToken`;
mapping entities straight to JSON; leaking SQL errors into `CommonResponseDto.SqlError`.
