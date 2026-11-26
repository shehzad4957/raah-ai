using System.Text.Json;
using Microsoft.EntityFrameworkCore;
using Raah.Domain.Entities;
using Raah.Domain.Enums;
using Raah.Infrastructure.Persistence;

namespace Raah.Infrastructure.Runs;

/// <summary>Persists a final report as normalized rows. Opportunities are matched by slug, sources by URL hash, cycles by
/// (opportunity, label). An existing cycle is never overwritten: only a new verification result and status are recorded.</summary>
internal sealed class RunResultWriter(RaahDbContext db, TimeProvider timeProvider)
{
    // Entities added earlier in the same report are not yet in the database; without these caches a second result that
    // shares a source page or opportunity would insert a duplicate and violate the unique indexes.
    private readonly Dictionary<string, OpportunitySource> _sourcesByHash = new();
    private readonly Dictionary<string, Opportunity> _opportunitiesBySlug = new();
    private readonly Dictionary<(Guid, string), OpportunityCycle> _cycles = new();

    public async Task WriteAsync(AgentExecution execution, AiReport report, CancellationToken cancellationToken)
    {
        var now = timeProvider.GetUtcNow().UtcDateTime;
        foreach (var result in report.Results ?? [])
        {
            var sources = await UpsertSourcesAsync(result.Record.Sources, cancellationToken);
            var cycle = await UpsertCycleAsync(result.Record, sources, cancellationToken);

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

    private async Task<OpportunityCycle> UpsertCycleAsync(AiRecord record, Dictionary<string, OpportunitySource> sources, CancellationToken ct)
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
        if (!_cycles.TryGetValue(key, out var cycle))
        {
            cycle = await db.OpportunityCycles.SingleOrDefaultAsync(c => c.OpportunityId == opportunity.Id && c.CycleLabel == record.Cycle.CycleLabel, ct)
                    ?? AddNewCycle(opportunity, record.Cycle, sources);
            _cycles[key] = cycle;
        }

        // Existing cycles keep their requirements and evidence; only the latest verification is added.
        cycle.VerificationStatus = verification.Status;
        cycle.LastCheckedAt = verification.CheckedAt.UtcDateTime;
        cycle.VerificationResults.Add(new VerificationResult
        {
            Status = verification.Status,
            ChecksJson = verification.Checks.GetRawText(),
            ConflictsJson = verification.Conflicts.GetRawText(),
            CheckedAt = verification.CheckedAt.UtcDateTime,
        });
        return cycle;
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

    private static ExtractedEvidence? Evidence(OpportunityCycle cycle, Dictionary<string, OpportunitySource> sources, AiEvidence? evidence,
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
        };
        cycle.Evidence.Add(row);
        return row;
    }

    private static string Clip(string value, int max) => value.Length <= max ? value : value[..max];
}
