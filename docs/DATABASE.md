# Database

Engine: SQL Server 2022 Express, local instance `.`, Windows auth.
Databases: `RaahAi` (development — created and migrated 2026-11-23, 21 tables + history), `RaahAi_Test` (integration tests, reset per run by a name-guarded fixture).
Identity tables (implemented): Users (email unique, normalized), Roles (Student=1, Admin=2, seeded), Permissions (`opportunities.review`,
`users.manage`, seeded), UserRoles, RolePermissions (Admin has all), RefreshTokens (SHA-256 hash unique, FamilyId index).
Legacy: `RaahAi_Dev` holds the superseded Phase-1 schema (no data). It is left untouched until the user approves dropping it.

## Conventions
Plural tables, `Guid` PKs (EF sequential), enums as `nvarchar(40)` strings, UTC `datetime2`, explicit max lengths,
explicit `OnDelete` (cascade only for owned children), every record carries `DataOrigin` (Live, DemoFixture) where relevant.

## Domain tables (implemented in migration `InitialSchema`, 2026-11-23)

| Table | Purpose / key fields |
|---|---|
| StudentProfiles | One per user (UserId unique): Region, District, Domicile, Nationality, EducationLevel, DesiredDegree, HouseholdMonthlyIncomePkr? (≥ 0), DateOfBirth?, AiProcessingConsentAt? |
| AcademicRecords | StudentProfileId, Level (unique per profile), Board?, PassingYear?, ObtainedMarks?, TotalMarks?, Percentage?, Cgpa?, CgpaScale? (checks: marks both-or-neither and obtained ≤ total; 0–100 %; cgpa ≤ scale) |
| Opportunities | Stable identity: Slug (unique), Name, Sponsor, OpportunityType, Country |
| OpportunityCycles | One intake: OpportunityId, CycleLabel (unique per opportunity), TargetLevel?, OpensOn?, ClosesOn? (≥ OpensOn), ApplicationUrl?, Procedure?, RequiredDocumentsJson, VerificationStatus, LastCheckedAt?, DataOrigin, RowVersion. Never overwritten |
| OpportunitySources | Url, UrlHash (SHA-256 of canonical URL, unique), Domain, Title?, ContentType?, ContentHash?, PublishedOn?, RetrievedAt, LastCheckedAt, Reachable, FailureReason? |
| CycleSources | (CycleId, SourceId) composite key |
| EligibilityRequirements | CycleId, ParentId? (self-reference → AND/OR tree), NodeType (And/Or/Condition), ConditionType (required iff Condition), Operator?, ValueJson (with unit), Description, IsMandatory, EvidenceId?, SortOrder |
| ExtractedEvidence | CycleId, SourceId, FieldName, Passage, Locator?, Confidence?, VerifiedAt?, PromptVersion? (both since 2026-12-12, D-045) |
| VerificationResults | CycleId, Status, ChecksJson, ConflictsJson, CheckedAt |
| AgentExecutions | UserId (owner), StudentProfileId?, State, RequestText? (redacted), ProfileSnapshotJson, Error?, CreatedAt, StartedAt?, CompletedAt?, LeaseExpiresAt? |
| AgentExecutionSteps | ExecutionId, Sequence (unique per run), State, Agent, Tool?, InputSummary?, OutputSummary?, Status, StartedAt, DurationMs?, SourceUrlsJson, Error? |
| EligibilityEvaluations | ExecutionId, CycleId (unique pair), Classification, MatchedJson, FailedJson, MissingJson, Explanation, EvidenceRefsJson, EngineVersion, EvaluatedAt |
| ApplicationPlans / ApplicationTasks | Plan: EvaluationId (unique), Summary. Task: PlanId, Title, Detail?, DueOn?, Origin (Official/Suggested), Status, EvidenceId?, SortOrder, CompletedAt? |
| CycleRevisions | CycleId (cascade), FirstSeenInExecutionId? (pointer, no FK), FactsFingerprint char(64) (unique with CycleId), FactsJson, ChangesJson, SourceContentChanged, PromptVersion?, Status (PendingReview/Accepted/Rejected), FirstSeenAt, LastSeenAt, TimesSeen (check: >= 1, LastSeenAt >= FirstSeenAt). A later reading whose facts differ from the stored cycle (D-045) |
| AuditLogs | UserId?, Action, EntityType, EntityId?, Details?, CreatedAt |

Delete behaviour: cascade only for owned children (user → profile → academic records; user → executions → steps/evaluations → plan → tasks;
cycle → sources link/evidence/requirements/verification). Opportunities, cycles and sources are never deleted through cascades.

## Migration history
| Migration | Database | Status |
|---|---|---|
| `20261123130353_InitialSchema` (Phase 1, superseded design) | `RaahAi_Dev` only | Code removed from the repository; the legacy database still contains it (untouched) |
| `20261123134312_InitialSchema` (navigator model + identity) | `RaahAi`, `RaahAi_Test` | Applied and verified with sqlcmd (22 tables incl. history, seeded roles/permissions) |
| `20261123162125_NavigatorRuns` (additive: `Opportunities.OpportunityType` → NULL; `ApplicationPlans.SummarySource` nvarchar(20) NOT NULL DEFAULT 'template'; `AgentExecutions.ResultJson` nvarchar(max) NULL; index (State, CompletedAt)) | `RaahAi`, `RaahAi_Test` | Applied to `RaahAi` on 2026-11-23 (`dotnet ef database update --no-build`, because Visual Studio was running the API and locked `bin/`); verified with sqlcmd: history row present, `ResultJson` nvarchar NULL, `SummarySource` nvarchar NOT NULL, `OpportunityType` NULL |

| `20261212121559_CycleRevisionsAndEvidenceProvenance` (additive: table `CycleRevisions`; `ExtractedEvidence.VerifiedAt` datetime2 NULL, `PromptVersion` nvarchar(40) NULL) | `RaahAi`, `RaahAi_Test` | SQL reviewed (only ADD/CREATE). Applied to `RaahAi` 2026-12-12; verified with sqlcmd (history row, columns, table, 2 indexes; 17 cycles / 182 evidence / 25 runs unchanged). Rollback: `dotnet ef database update ProfileTargetInstitution` |
Persistence of a run (`Infrastructure/Runs/RunResultWriter.cs`): opportunities matched by slug, sources by URL hash, cycles by
(opportunity, label). Existing cycles are never overwritten (only a new VerificationResult row and status); a reading with different facts is kept as a `CycleRevisions` row (D-045). New cycles store the
requirement tree as rows (self-referencing), evidence rows linked to sources, required documents JSON. Evaluations, plans and tasks
(with evidence links) are inserted per run; the full report JSON is kept on `AgentExecutions.ResultJson`. All in one SaveChanges.
