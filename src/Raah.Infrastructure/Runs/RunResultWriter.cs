using System.Text.Json;
using System.Text.Json.Nodes;
using Microsoft.EntityFrameworkCore;
using Raah.Domain.Entities;
using Raah.Domain.Enums;
using Raah.Infrastructure.Persistence;

namespace Raah.Infrastructure.Runs;

/// <summary>Persists a final report as normalized rows. Opportunities are matched by slug, sources by URL hash, cycles by
/// (opportunity, label). An existing cycle is never overwritten: only a new verification result and status are recorded.
/// When a later reading of an existing cycle states different facts, the reading is kept as a <see cref="CycleRevision"/>
/// for review and the cycle is flagged NeedsReview (Gate 2c, D-045) instead of the difference being discarded.</summary>
internal sealed class RunResultWriter(RaahDbContext db, TimeProvider timeProvider)
{
    // Entities added earlier in the same report are not yet in the database; without these caches a second result that
    // shares a source page or opportunity would insert a duplicate and violate the unique indexes.
    private readonly Dictionary<string, OpportunitySource> _sourcesByHash = new();
    private readonly Dictionary<string, Opportunity> _opportunitiesBySlug = new();
    private readonly Dictionary<(Guid, string), OpportunityCycle> _cycles = new();

    // Content fingerprint each source had in the database before this report overwrote it (null = new or unknown).
    private readonly Dictionary<string, string?> _previousContentHash = new();
    private readonly List<string> _changeNotes = [];

    // Provenance stamp for evidence rows written while processing the current result.
    private EvidenceStamp _stamp = new(null, null);

    /// <summary>Plain-language notes for the student about cycles whose official details changed since RAAH stored them.</summary>
    public IReadOnlyList<string> ChangeNotes => _changeNotes;

    public async Task WriteAsync(AgentExecution execution, AiReport report, CancellationToken cancellationToken)
    {
        var now = timeProvider.GetUtcNow().UtcDateTime;
        foreach (var result in report.Results ?? [])
        {
            var incoming = result.Record.Cycle;
            _stamp = new EvidenceStamp(
                incoming.ExtractionPromptVersion is null ? null : Clip(incoming.ExtractionPromptVersion, 40),
                incoming.Verification.Status == VerificationStatus.Verified ? incoming.Verification.CheckedAt.UtcDateTime : null);
            var sources = await UpsertSourcesAsync(result.Record.Sources, cancellationToken);
            var cycle = await UpsertCycleAsync(execution, result.Record, sources, now, cancellationToken);

            var evaluation = new EligibilityEvaluation
            {
                Id = Guid.NewGuid(),
                ExecutionId = execution.Id,
                CycleId = cycle.Id,
                Classification = result.Evaluation.Classification,
                MatchedJson = result.Evaluation.Matched.GetRawText(),
                FailedJson = result.Evaluation.Failed.GetRawText(),
                MissingJson = result.Evaluation.Missing.GetRawText(),
                Explanation = Clip(result.Evaluation.Explanation, 4000),
                EvidenceRefsJson = JsonSerializer.Serialize(result.Record.Sources.Select(s => s.Url)),
                EngineVersion = Clip(result.Evaluation.EngineVersion, 20),
                EvaluatedAt = now,
            };
            db.EligibilityEvaluations.Add(evaluation);

            if (result.Plan is { } plan)
            {
                var entity = new ApplicationPlan
                {
                    Id = Guid.NewGuid(), EvaluationId = evaluation.Id, Summary = Clip(plan.Summary, 4000),
                    SummarySource = plan.SummarySource == "ai" ? "ai" : "template", CreatedAt = now,
                };
                var order = 0;
                foreach (var task in plan.Tasks ?? [])
                {
                    entity.Tasks.Add(new ApplicationTask
                    {
                        Title = Clip(task.Title, 300), Detail = task.Detail is null ? null : Clip(task.Detail, 2000), DueOn = task.DueOn,
                        Origin = task.Origin, SortOrder = order++, Evidence = Evidence(cycle, sources, task.Evidence, "task", now),
                    });
                }

                db.ApplicationPlans.Add(entity);
            }
        }
    }

    private async Task<Dictionary<string, OpportunitySource>> UpsertSourcesAsync(List<AiSource> incoming, CancellationToken ct)
    {
        var unknown = incoming.Select(s => s.UrlHash).Where(h => !_sourcesByHash.ContainsKey(h)).Distinct().ToList();
        foreach (var stored in await db.OpportunitySources.Where(s => unknown.Contains(s.UrlHash)).ToListAsync(ct))
        {
            _sourcesByHash[stored.UrlHash] = stored;
        }

        var byUrl = new Dictionary<string, OpportunitySource>();
        foreach (var source in incoming)
        {
            if (!_sourcesByHash.TryGetValue(source.UrlHash, out var entity))
            {
                entity = new OpportunitySource { Id = Guid.NewGuid(), UrlHash = source.UrlHash };
                db.OpportunitySources.Add(entity);
                _sourcesByHash[source.UrlHash] = entity;
            }

            _previousContentHash.TryAdd(source.UrlHash, entity.ContentHash);

            entity.Url = Clip(source.Url, 2048);
            entity.Domain = Clip(source.Domain, 253);
            entity.Title = source.Title is null ? entity.Title : Clip(source.Title, 500);
            entity.ContentType = source.ContentType ?? entity.ContentType;
            entity.ContentHash = source.ContentHash ?? entity.ContentHash;
            entity.PublishedOn = source.PublishedOn ?? entity.PublishedOn;
            entity.RetrievedAt = source.RetrievedAt.UtcDateTime;
            entity.LastCheckedAt = source.RetrievedAt.UtcDateTime;
            entity.Reachable = source.Reachable;
            entity.FailureReason = source.FailureReason;
            byUrl[source.Url] = entity;
        }

        return byUrl;
    }

    private async Task<OpportunityCycle> UpsertCycleAsync(AgentExecution execution, AiRecord record, Dictionary<string, OpportunitySource> sources,
                                                          DateTime now, CancellationToken ct)
    {
        if (!_opportunitiesBySlug.TryGetValue(record.Slug, out var opportunity))
        {
            opportunity = await db.Opportunities.SingleOrDefaultAsync(o => o.Slug == record.Slug, ct);
            if (opportunity is null)
            {
                opportunity = new Opportunity { Id = Guid.NewGuid(), Slug = record.Slug };
                db.Opportunities.Add(opportunity);
            }

            _opportunitiesBySlug[record.Slug] = opportunity;
        }

        opportunity.Name = Clip(record.Name, 300);
        opportunity.Sponsor = Clip(record.Sponsor, 200);
        opportunity.OpportunityType = record.OpportunityType ?? opportunity.OpportunityType;
        opportunity.Country = Clip(record.Country, 100);

        var verification = record.Cycle.Verification;
        var key = (opportunity.Id, record.Cycle.CycleLabel);
        string? changeSummary = null;
        if (!_cycles.TryGetValue(key, out var cycle))
        {
            cycle = await db.OpportunityCycles.Include(c => c.Requirements)
                .SingleOrDefaultAsync(c => c.OpportunityId == opportunity.Id && c.CycleLabel == record.Cycle.CycleLabel, ct);
            if (cycle is null)
            {
                cycle = AddNewCycle(opportunity, record.Cycle, sources);
            }
            else
            {
                changeSummary = await RecordRevisionIfChangedAsync(execution, cycle, record, now, ct);
            }

            _cycles[key] = cycle;
        }

        // Existing cycles keep their requirements and evidence; only the latest verification is added. A pending revision
        // lowers Verified to NeedsReview (stronger statuses such as Rejected or Expired are kept).
        var status = changeSummary is not null && verification.Status == VerificationStatus.Verified ? VerificationStatus.NeedsReview : verification.Status;
        var conflicts = JsonNode.Parse(verification.Conflicts.GetRawText()) as JsonArray ?? [];
        if (changeSummary is not null)
        {
            conflicts.Add(changeSummary);
        }

        cycle.VerificationStatus = status;
        cycle.LastCheckedAt = verification.CheckedAt.UtcDateTime;
        cycle.VerificationResults.Add(new VerificationResult
        {
            Status = status,
            ChecksJson = verification.Checks.GetRawText(),
            ConflictsJson = conflicts.ToJsonString(),
            CheckedAt = verification.CheckedAt.UtcDateTime,
        });
        return cycle;
    }

    /// <summary>Compares a reading with the stored cycle. Returns a conflict summary when the facts differ and the version is
    /// pending review; null when they match or the same version was already reviewed (accepted or rejected).</summary>
    private async Task<string?> RecordRevisionIfChangedAsync(AgentExecution execution, OpportunityCycle cycle, AiRecord record, DateTime now,
                                                             CancellationToken ct)
    {
        var stored = CycleFacts.FromStored(cycle);
        var read = CycleFacts.FromIncoming(record.Cycle);
        if (read.Canonical == stored.Canonical)
        {
            return null;
        }

        var changes = read.DifferencesFrom(stored);
        var contentChanged = record.Sources.Any(s => s.ContentHash is { } hash
            && _previousContentHash.TryGetValue(s.UrlHash, out var before) && before is not null && before != hash);
        var revision = await db.CycleRevisions.SingleOrDefaultAsync(r => r.CycleId == cycle.Id && r.FactsFingerprint == read.Fingerprint, ct);
        if (revision is null)
        {
            revision = new CycleRevision
            {
                CycleId = cycle.Id,
                FirstSeenInExecutionId = execution.Id,
                FactsFingerprint = read.Fingerprint,
                FactsJson = JsonSerializer.Serialize(record.Cycle, AiJson.Options),
                ChangesJson = JsonSerializer.Serialize(changes),
                SourceContentChanged = contentChanged,
                PromptVersion = _stamp.PromptVersion,
                FirstSeenAt = now,
                LastSeenAt = now,
            };
            db.CycleRevisions.Add(revision);
        }
        else
        {
            revision.LastSeenAt = now;
            revision.TimesSeen++;
            revision.SourceContentChanged |= contentChanged;
        }

        if (revision.Status != CycleRevisionStatus.PendingReview)
        {
            return null;
        }

        var shown = string.Join("; ", changes.Take(3)) + (changes.Count > 3 ? $"; and {changes.Count - 3} more" : "");
        _changeNotes.Add($"{record.Name}: the official source now states different details than when RAAH first stored this intake " +
                         $"({cycle.CreatedAt:d MMM yyyy}): {shown}. The details shown come from the latest reading; the change is recorded for review.");
        return $"The facts read differ from the stored version of this cycle ({changes.Count} change(s), " +
               $"{(contentChanged ? "source page changed" : "source page fingerprint unchanged or unknown")}); kept as a revision for review.";
    }

    private OpportunityCycle AddNewCycle(Opportunity opportunity, AiCycle incoming, Dictionary<string, OpportunitySource> sources)
    {
        var cycle = NewCycle(opportunity, incoming, sources);
        db.OpportunityCycles.Add(cycle);
        return cycle;
    }

    private OpportunityCycle NewCycle(Opportunity opportunity, AiCycle incoming, Dictionary<string, OpportunitySource> sources)
    {
        var now = timeProvider.GetUtcNow().UtcDateTime;
        var cycle = new OpportunityCycle
        {
            Id = Guid.NewGuid(),
            Opportunity = opportunity,
            CycleLabel = Clip(incoming.CycleLabel, 50),
            TargetLevel = incoming.TargetLevel,
            OpensOn = incoming.OpensOn,
            ClosesOn = incoming.ClosesOn,
            ApplicationUrl = incoming.ApplicationUrl is null ? null : Clip(incoming.ApplicationUrl, 2048),
            Procedure = incoming.Procedure is { Count: > 0 } steps ? Clip(string.Join("\n", steps), 4000) : null,
            RequiredDocumentsJson = JsonSerializer.Serialize(incoming.RequiredDocuments ?? [], AiJson.Options),
            DataOrigin = incoming.DataOrigin,
        };
        foreach (var source in sources.Values.Distinct())
        {
            cycle.Sources.Add(new CycleSource { Cycle = cycle, Source = source });
        }

        if (incoming.Requirements is { ValueKind: JsonValueKind.Object } root)
        {
            AddRequirement(cycle, sources, root, parent: null, sortOrder: 0, now);
        }

        return cycle;
    }

    private void AddRequirement(OpportunityCycle cycle, Dictionary<string, OpportunitySource> sources, JsonElement node,
                                EligibilityRequirement? parent, int sortOrder, DateTime now)
    {
        var nodeType = Enum.Parse<RequirementNodeType>(node.GetProperty("nodeType").GetString()!);
        var requirement = new EligibilityRequirement
        {
            Cycle = cycle,
            Parent = parent,
            NodeType = nodeType,
            SortOrder = sortOrder,
            IsMandatory = !node.TryGetProperty("isMandatory", out var mandatory) || mandatory.GetBoolean(),
            Description = Clip(node.TryGetProperty("description", out var d) && d.ValueKind == JsonValueKind.String
                ? d.GetString()! : nodeType.ToString(), 1000),
        };

        if (nodeType == RequirementNodeType.Condition)
        {
            requirement.ConditionType = Enum.Parse<ConditionType>(node.GetProperty("conditionType").GetString()!);
            requirement.Operator = node.TryGetProperty("operator", out var op) && op.ValueKind == JsonValueKind.String
                ? Enum.Parse<ConditionOperator>(op.GetString()!) : null;
            requirement.ValueJson = node.TryGetProperty("value", out var value) && value.ValueKind == JsonValueKind.Object
                ? Clip(value.GetRawText(), 2000) : null;
            var evidence = node.TryGetProperty("evidence", out var e) && e.ValueKind == JsonValueKind.Object
                ? e.Deserialize<AiEvidence>(AiJson.Options) : null;
            requirement.Evidence = Evidence(cycle, sources, evidence, requirement.ConditionType.ToString()!, now);
        }

        cycle.Requirements.Add(requirement);
        if (node.TryGetProperty("children", out var children) && children.ValueKind == JsonValueKind.Array)
        {
            var i = 0;
            foreach (var child in children.EnumerateArray())
            {
                AddRequirement(cycle, sources, child, requirement, i++, now);
            }
        }
    }

    private ExtractedEvidence? Evidence(OpportunityCycle cycle, Dictionary<string, OpportunitySource> sources, AiEvidence? evidence,
                                        string field, DateTime now)
    {
        if (evidence is null || !sources.TryGetValue(evidence.SourceUrl, out var source))
        {
            return null;
        }

        var row = new ExtractedEvidence
        {
            Cycle = cycle, Source = source, FieldName = Clip(field, 100), Passage = Clip(evidence.Passage, 4000),
            Locator = evidence.Locator is null ? null : Clip(evidence.Locator, 200), Confidence = evidence.Confidence, CreatedAt = now,
            VerifiedAt = _stamp.VerifiedAt, PromptVersion = _stamp.PromptVersion,
        };
        cycle.Evidence.Add(row);
        return row;
    }

    private static string Clip(string value, int max) => value.Length <= max ? value : value[..max];

    private sealed record EvidenceStamp(string? PromptVersion, DateTime? VerifiedAt);
}
