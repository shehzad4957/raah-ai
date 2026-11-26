using System.Collections;
using System.Reflection;
using Microsoft.AspNetCore.Components;
using Microsoft.AspNetCore.Components.Forms;

namespace Raah.Client.Components;

/// <summary>Shows the API's field errors (keys like "academicRecords[0].obtainedMarks") next to the matching inputs.
/// Errors whose path cannot be resolved are returned so the page can show them in a summary.</summary>
public sealed class ServerValidation : ComponentBase
{
    private ValidationMessageStore? _store;

    [CascadingParameter] private EditContext? CurrentEditContext { get; set; }

    protected override void OnInitialized()
    {
        if (CurrentEditContext is null)
        {
            throw new InvalidOperationException($"{nameof(ServerValidation)} must be placed inside an EditForm.");
        }

        _store = new ValidationMessageStore(CurrentEditContext);
        CurrentEditContext.OnValidationRequested += (_, _) => _store.Clear();
        CurrentEditContext.OnFieldChanged += (_, e) => _store.Clear(e.FieldIdentifier);
    }

    public IReadOnlyList<string> Display(IReadOnlyDictionary<string, string[]> errors)
    {
        _store!.Clear();
        var unplaced = new List<string>();
        foreach (var (key, messages) in errors)
        {
            if (Resolve(CurrentEditContext!.Model, key) is { } field)
            {
                _store.Add(field, messages);
            }
            else
            {
                unplaced.AddRange(messages);
            }
        }

        CurrentEditContext!.NotifyValidationStateChanged();
        return unplaced;
    }

    internal static FieldIdentifier? Resolve(object model, string path)
    {
        object? current = model;
        var parts = path.Split('.');
        for (var i = 0; i < parts.Length; i++)
        {
            var (name, index) = ParsePart(parts[i]);
            var property = current?.GetType().GetProperty(name, BindingFlags.Public | BindingFlags.Instance | BindingFlags.IgnoreCase);
            if (property is null)
            {
                return null;
            }

            if (i == parts.Length - 1 && index is null)
            {
                return new FieldIdentifier(current!, property.Name);
            }

            current = property.GetValue(current);
            if (index is not null)
            {
                current = current is IList list && index < list.Count ? list[index.Value] : null;
                if (i == parts.Length - 1)
                {
                    return null; // an item-level error without a field: shown in the summary
                }
            }
        }

        return null;
    }

    private static (string Name, int? Index) ParsePart(string part)
    {
        var open = part.IndexOf('[');
        return open < 0 ? (part, null) : (part[..open], int.TryParse(part[(open + 1)..^1], out var i) ? i : null);
    }
}
