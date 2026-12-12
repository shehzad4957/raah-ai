using System.Globalization;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using Raah.Domain.Entities;
using Raah.Domain.Enums;

namespace Raah.Infrastructure.Runs;

/// <summary>The comparable facts of one opportunity cycle (Gate 2c, audit F-1): dates, application link, target level, required
/// document names and the requirement tree (condition type, operator, value, mandatory flag, AND/OR grouping).
/// Deliberately ignored: wording (requirement descriptions, procedure text, evidence passages), which the model rephrases on
/// every reading, and the order of conditions, documents and set values. Text is compared case- and whitespace-insensitively,
/// numbers by value (50 = 50.0). Known limit: two "Other" conditions differ only in wording, so a changed "Other" text is not seen.</summary>
internal sealed class CycleFacts
{
    private CycleFacts(string? opensOn, string? closesOn, string? targetLevel, string? applicationUrl, IReadOnlyList<string> documents,
                       string requirements, IReadOnlyList<string> conditions)
    {
        OpensOn = opensOn;
        ClosesOn = closesOn;
        TargetLevel = targetLevel;
        ApplicationUrl = applicationUrl;
        Documents = documents;
        Requirements = requirements;
        Conditions = conditions;
        Canonical = string.Join('\n',
            $"opensOn={opensOn}", $"closesOn={closesOn}", $"targetLevel={targetLevel}", $"applicationUrl={applicationUrl}",
            $"documents={string.Join('|', documents)}", $"requirements={requirements}");
        Fingerprint = Convert.ToHexStringLower(SHA256.HashData(Encoding.UTF8.GetBytes(Canonical)));
    }

    public string? OpensOn { get; }
    public string? ClosesOn { get; }
    public string? TargetLevel { get; }
    public string? ApplicationUrl { get; }
    public IReadOnlyList<string> Documents { get; }
    public string Requirements { get; }
    public IReadOnlyList<string> Conditions { get; }
    public string Canonical { get; }
    public string Fingerprint { get; }

    public static CycleFacts FromStored(OpportunityCycle cycle)
    {
        var documents = new List<string>();
        try
        {
            using var json = JsonDocument.Parse(cycle.RequiredDocumentsJson);
            documents.AddRange(json.RootElement.EnumerateArray()
                .Select(d => d.TryGetProperty("name", out var name) && name.ValueKind == JsonValueKind.String ? name.GetString() : null)
                .OfType<string>());
        }
        catch (JsonException)
        {
            documents.Add(cycle.RequiredDocumentsJson); // unreadable: compared as-is, so any later reading shows up as a difference
        }

        var byParent = cycle.Requirements.ToLookup(r => r.ParentId);
        var conditions = new List<string>();
        var roots = byParent[null].OrderBy(r => r.SortOrder).Select(r => Stored(r, byParent, conditions)).ToList();
        return Create(cycle.OpensOn, cycle.ClosesOn, cycle.TargetLevel, cycle.ApplicationUrl, documents, roots, conditions);
    }

    public static CycleFacts FromIncoming(AiCycle cycle)
    {
        var conditions = new List<string>();
        var roots = cycle.Requirements is { ValueKind: JsonValueKind.Object } root ? [Incoming(root, conditions)] : new List<string>();
        return Create(cycle.OpensOn, cycle.ClosesOn, cycle.TargetLevel, cycle.ApplicationUrl,
            (cycle.RequiredDocuments ?? []).Select(d => d.Name), roots, conditions);
    }

    /// <summary>Readable differences, e.g. "closing date: not stated -> 2027-01-31", "requirement added: MinPercentage Gte ...".</summary>
    public IReadOnlyList<string> DifferencesFrom(CycleFacts stored)
    {
        var changes = new List<string>();
        Scalar(changes, "opening date", stored.OpensOn, OpensOn);
        Scalar(changes, "closing date", stored.ClosesOn, ClosesOn);
        Scalar(changes, "target level", stored.TargetLevel, TargetLevel);
        Scalar(changes, "application link", stored.ApplicationUrl, ApplicationUrl);
        changes.AddRange(Except(stored.Documents, Documents).Select(d => $"document no longer listed: {d}"));
        changes.AddRange(Except(Documents, stored.Documents).Select(d => $"document added: {d}"));
        var removed = Except(stored.Conditions, Conditions);
        var added = Except(Conditions, stored.Conditions);
        changes.AddRange(removed.Select(c => $"requirement no longer stated: {c}"));
        changes.AddRange(added.Select(c => $"requirement added: {c}"));
        if (removed.Count == 0 && added.Count == 0 && stored.Requirements != Requirements)
        {
            changes.Add("requirement grouping changed (which conditions are alternatives or mandatory)");
        }

        return changes;
    }

    private static CycleFacts Create(DateOnly? opensOn, DateOnly? closesOn, EducationLevel? level, string? applicationUrl,
                                     IEnumerable<string> documents, List<string> roots, List<string> conditions)
    {
        conditions.Sort(StringComparer.Ordinal);
        roots.Sort(StringComparer.Ordinal);
        return new CycleFacts(Date(opensOn), Date(closesOn), level?.ToString(), string.IsNullOrWhiteSpace(applicationUrl) ? null : applicationUrl.Trim(),
            documents.Select(Text).Where(d => d.Length > 0).Distinct().Order(StringComparer.Ordinal).ToList(),
            string.Join("; ", roots), conditions);
    }

    private static string Stored(EligibilityRequirement node, ILookup<Guid?, EligibilityRequirement> byParent, List<string> conditions)
    {
        if (node.NodeType == RequirementNodeType.Condition)
        {
            var value = node.ValueJson is null ? "" : TryCanonical(node.ValueJson);
            return AddCondition(conditions, node.ConditionType?.ToString(), node.Operator?.ToString(), value, node.IsMandatory);
        }

        var children = byParent[node.Id].Select(c => Stored(c, byParent, conditions));
        return Group(node.NodeType.ToString(), node.IsMandatory, children);
    }

    private static string Incoming(JsonElement node, List<string> conditions)
    {
        var nodeType = node.GetProperty("nodeType").GetString();
        var mandatory = !node.TryGetProperty("isMandatory", out var m) || m.ValueKind != JsonValueKind.False;
        if (nodeType == nameof(RequirementNodeType.Condition))
        {
            var op = node.TryGetProperty("operator", out var o) && o.ValueKind == JsonValueKind.String ? o.GetString() : null;
            var value = node.TryGetProperty("value", out var v) && v.ValueKind == JsonValueKind.Object ? CanonicalJson(v) : "";
            return AddCondition(conditions, node.GetProperty("conditionType").GetString(), op, value, mandatory);
        }

        var children = node.TryGetProperty("children", out var c) && c.ValueKind == JsonValueKind.Array
            ? c.EnumerateArray().Select(child => Incoming(child, conditions)) : [];
        return Group(nodeType ?? "", mandatory, children);
    }

    private static string AddCondition(List<string> conditions, string? type, string? op, string value, bool mandatory)
    {
        var text = string.Join(' ', new[] { type, op, value, mandatory ? null : "(optional)" }.Where(p => !string.IsNullOrEmpty(p)));
        conditions.Add(text);
        return text;
    }

    private static string Group(string type, bool mandatory, IEnumerable<string> children) =>
        $"{type}{(mandatory ? "" : " (optional)")}[{string.Join("; ", children.Order(StringComparer.Ordinal))}]";

    private static string TryCanonical(string json)
    {
        try
        {
            using var doc = JsonDocument.Parse(json);
            return CanonicalJson(doc.RootElement);
        }
        catch (JsonException)
        {
            return json;
        }
    }

    /// <summary>Objects with sorted keys, arrays as sorted sets (requirement values are sets), text normalized, numbers by value.</summary>
    private static string CanonicalJson(JsonElement element) => element.ValueKind switch
    {
        JsonValueKind.Object => "{" + string.Join(",", element.EnumerateObject().OrderBy(p => p.Name, StringComparer.Ordinal)
            .Select(p => $"{p.Name}:{CanonicalJson(p.Value)}")) + "}",
        JsonValueKind.Array => "[" + string.Join(",", element.EnumerateArray().Select(CanonicalJson).Order(StringComparer.Ordinal)) + "]",
        JsonValueKind.String => Text(element.GetString()),
        JsonValueKind.Number => element.TryGetDecimal(out var d) ? d.ToString("0.############################", CultureInfo.InvariantCulture) : element.GetRawText(),
        _ => element.GetRawText(),
    };

    private static string Text(string? value) => string.Join(' ', (value ?? "").Split((char[]?)null, StringSplitOptions.RemoveEmptyEntries)).ToLowerInvariant();

    private static string? Date(DateOnly? value) => value?.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture);

    private static void Scalar(List<string> changes, string label, string? before, string? after)
    {
        if (before != after)
        {
            changes.Add($"{label}: {before ?? "not stated"} -> {after ?? "not stated"}");
        }
    }

    /// <summary>Multiset difference: items of <paramref name="left"/> not matched one-for-one in <paramref name="right"/>.</summary>
    private static List<string> Except(IReadOnlyList<string> left, IReadOnlyList<string> right)
    {
        var remaining = right.GroupBy(x => x).ToDictionary(g => g.Key, g => g.Count());
        var result = new List<string>();
        foreach (var item in left)
        {
            if (remaining.TryGetValue(item, out var count) && count > 0)
            {
                remaining[item] = count - 1;
            }
            else
            {
                result.Add(item);
            }
        }

        return result;
    }
}
