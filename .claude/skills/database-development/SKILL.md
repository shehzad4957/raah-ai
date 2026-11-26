---
name: database-development
description: Use when changing Raah AI EF Core entities, configurations, migrations, indexes, seed data or queries against SQL Server.
---

# Database development (Raah AI)

## Purpose
Safe, reviewed, migration-driven schema evolution that preserves data.

## When to use
Changes to `src/Raah.Infrastructure/Persistence/**`, entity shape changes in `Raah.Domain`, query performance work, seed data.

## Required context
`docs/DATABASE.md`, existing migrations, global DB safety rules. Local instance `.` hosts unrelated databases — only `RaahAi` (dev),
`RaahAi_Test` (tests) and the legacy `RaahAi_Dev` (untouched until the user approves dropping it) are ours.

## Engineering rules
- Schema changes only via EF Core migrations; explain impact + rollback before applying; get explicit approval for schema changes.
- Never drop/truncate/bulk-delete without explicit approval. Never point tools at another database.
- Fluent configuration in `IEntityTypeConfiguration<T>` classes; explicit max lengths, precision, indexes, FK delete behaviour.
- Enums as strings. UTC timestamps. Concurrency tokens on mutable aggregates.
- Review generated migration code before applying; check for unintended drops/renames.

## Workflow
1. Update entity + configuration. 2. `dotnet ef migrations add <Name> -p src/Raah.Infrastructure -s src/Raah.Api`. 3. Review the migration and the
`migrations script` SQL. 4. Present impact/rollback; wait for approval. 5. `dotnet ef database update` on `RaahAi_Dev`. 6. Verify with `sqlcmd` against the actual DB.
7. Update `docs/DATABASE.md` (tables + migration history).

## Validation checklist
- [ ] Migration reviewed, no unintended destructive ops
- [ ] Applied and verified against the real DB (not assumed)
- [ ] Integration tests pass
- [ ] DATABASE.md migration history updated

## Common mistakes
Editing an applied migration; cascading deletes across user data; missing unique constraints for idempotency; storing PDFs in tables; nvarchar(max) everywhere.
