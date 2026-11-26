using System.ComponentModel.DataAnnotations;

namespace Raah.Application.Common;

internal static class RequestValidator
{
    /// <summary>Applies DataAnnotations (recursively into list items) and throws <see cref="RequestValidationException"/> on failure.</summary>
    public static void Validate(object request, IDictionary<string, List<string>>? extraErrors = null)
    {
        var errors = new Dictionary<string, List<string>>();
        Collect(request, prefix: null, errors);
        if (extraErrors is not null)
        {
            foreach (var (key, messages) in extraErrors)
            {
                Add(errors, key, messages);
            }
        }

        if (errors.Count > 0)
        {
            throw new RequestValidationException(errors.ToDictionary(e => e.Key, e => e.Value.ToArray()));
        }
    }

    private static void Collect(object instance, string? prefix, Dictionary<string, List<string>> errors)
    {
        var results = new List<ValidationResult>();
        Validator.TryValidateObject(instance, new ValidationContext(instance), results, validateAllProperties: true);
        foreach (var result in results)
        {
            foreach (var member in result.MemberNames.DefaultIfEmpty(string.Empty))
            {
                Add(errors, Key(prefix, member), [result.ErrorMessage ?? "Invalid value."]);
            }
        }

        foreach (var property in instance.GetType().GetProperties())
        {
            if (property.GetIndexParameters().Length == 0 && property.GetValue(instance) is System.Collections.IList list)
            {
                for (var i = 0; i < list.Count; i++)
                {
                    if (list[i] is { } item && item.GetType().IsClass && item is not string)
                    {
                        Collect(item, $"{Key(prefix, property.Name)}[{i}]", errors);
                    }
                }
            }
        }
    }

    private static string Key(string? prefix, string member)
    {
        var name = member.Length == 0 ? member : char.ToLowerInvariant(member[0]) + member[1..];
        return string.IsNullOrEmpty(prefix) ? name : string.IsNullOrEmpty(name) ? prefix : $"{prefix}.{name}";
    }

    private static void Add(Dictionary<string, List<string>> errors, string key, IEnumerable<string> messages)
    {
        if (!errors.TryGetValue(key, out var list))
        {
            errors[key] = list = [];
        }

        list.AddRange(messages);
    }
}
