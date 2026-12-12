using System.Text.Json;
using Raah.Domain.Entities;
using Raah.Domain.Enums;
using Raah.Infrastructure.Runs;

namespace Raah.Api.IntegrationTests;

/// <summary>Comparison rules for later readings of a stored cycle (Gate 2c, D-045). No database needed.</summary>
public sealed class CycleFactsTests
{
    private static AiCycle Cycle(string requirements, string? closesOn = null, string documents = """[{"name":"CNIC copy"}]""") =>
        JsonSerializer.Deserialize<AiCycle>(
            """{"cycleLabel":"2026","opensOn":null,"closesOn":""" + (closesOn is null ? "null" : $"\"{closesOn}\"")
            + ""","applicationUrl":null,"requiredDocuments":""" + documents + ""","requirements":""" + requirements
            + ""","dataOrigin":"Live","verification":{"status":"Verified","checks":[],"conflicts":[],"checkedAt":"2026-12-12T00:00:00Z"}}""",
            AiJson.Options)!;

    private const string Base = """
        {"nodeType":"And","isMandatory":true,"children":[
          {"nodeType":"Condition","conditionType":"MinPercentage","operator":"Gte","value":{"kind":"number","value":60,"unit":"percent"},"description":"60% in HSSC","isMandatory":true},
          {"nodeType":"Or","isMandatory":true,"children":[
            {"nodeType":"Condition","conditionType":"Domicile","operator":"In","value":{"kind":"text_set","values":["Gilgit-Baltistan","AJK"]},"description":"GB","isMandatory":true},
            {"nodeType":"Condition","conditionType":"MaxAge","operator":"Lte","value":{"kind":"number","value":22,"unit":"years"},"description":"age","isMandatory":true}]}]}
        """;

    [Fact]
    public void Numbers_by_value_sets_and_order_text_case_and_wording_do_not_count()
    {
        var same = Base.Replace("\"value\":60", "\"value\":60.0").Replace("[\"Gilgit-Baltistan\",\"AJK\"]", "[\"ajk\",\" gilgit-baltistan\"]")
                       .Replace("60% in HSSC", "Sixty percent in intermediate");
        var documents = """[{"name":"  cnic   COPY "}]""";

        Assert.Equal(CycleFacts.FromIncoming(Cycle(Base)).Fingerprint, CycleFacts.FromIncoming(Cycle(same, documents: documents)).Fingerprint);
    }

    [Fact]
    public void Moving_a_condition_out_of_an_or_group_is_a_grouping_change()
    {
        var regrouped = """
            {"nodeType":"And","isMandatory":true,"children":[
              {"nodeType":"Condition","conditionType":"MinPercentage","operator":"Gte","value":{"kind":"number","value":60,"unit":"percent"},"description":"x","isMandatory":true},
              {"nodeType":"Condition","conditionType":"Domicile","operator":"In","value":{"kind":"text_set","values":["Gilgit-Baltistan","AJK"]},"description":"x","isMandatory":true},
              {"nodeType":"Condition","conditionType":"MaxAge","operator":"Lte","value":{"kind":"number","value":22,"unit":"years"},"description":"x","isMandatory":true}]}
            """;

        var changes = CycleFacts.FromIncoming(Cycle(regrouped)).DifferencesFrom(CycleFacts.FromIncoming(Cycle(Base)));

        Assert.Equal(["requirement grouping changed (which conditions are alternatives or mandatory)"], changes);
    }

    [Fact]
    public void Stored_rows_compare_equal_to_the_reading_they_came_from()
    {
        var and = new EligibilityRequirement { Id = Guid.NewGuid(), NodeType = RequirementNodeType.And, IsMandatory = true };
        var or = new EligibilityRequirement { Id = Guid.NewGuid(), ParentId = and.Id, NodeType = RequirementNodeType.Or, IsMandatory = true, SortOrder = 1 };
        var stored = new OpportunityCycle
        {
            RequiredDocumentsJson = """[{"name":"CNIC copy","evidence":null}]""",
            Requirements =
            [
                and, or,
                new() { ParentId = and.Id, NodeType = RequirementNodeType.Condition, ConditionType = ConditionType.MinPercentage,
                        Operator = ConditionOperator.Gte, ValueJson = """{"kind":"number","value":60,"unit":"percent"}""", IsMandatory = true },
                new() { ParentId = or.Id, NodeType = RequirementNodeType.Condition, ConditionType = ConditionType.Domicile,
                        Operator = ConditionOperator.In, ValueJson = """{"kind":"text_set","values":["Gilgit-Baltistan","AJK"]}""", IsMandatory = true },
                new() { ParentId = or.Id, NodeType = RequirementNodeType.Condition, ConditionType = ConditionType.MaxAge, SortOrder = 1,
                        Operator = ConditionOperator.Lte, ValueJson = """{"kind":"number","value":22,"unit":"years"}""", IsMandatory = true },
            ],
        };

        var read = CycleFacts.FromIncoming(Cycle(Base));
        Assert.Equal(read.Canonical, CycleFacts.FromStored(stored).Canonical);

        var later = CycleFacts.FromIncoming(Cycle(Base.Replace("\"value\":22", "\"value\":24"), closesOn: "2027-02-01", documents: "[]"));
        Assert.Equal(
            [
                "closing date: not stated -> 2027-02-01",
                "document no longer listed: cnic copy",
                "requirement no longer stated: MaxAge Lte {kind:number,unit:years,value:22}",
                "requirement added: MaxAge Lte {kind:number,unit:years,value:24}",
            ],
            later.DifferencesFrom(CycleFacts.FromStored(stored)));
    }
}
