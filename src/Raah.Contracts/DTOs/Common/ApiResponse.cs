namespace Raah.Contracts.DTOs.Common;

/// <summary>Standard envelope for every API response body. The HTTP status code always reflects <see cref="Success"/>.</summary>
public sealed class ApiResponse<T>
{
    public bool Success { get; init; }
    public string Message { get; init; } = string.Empty;
    public T? Data { get; init; }

    public static ApiResponse<T> Ok(T data, string message = "OK") => new() { Success = true, Message = message, Data = data };

    public static ApiResponse<T> Fail(string message, T? data = default) => new() { Success = false, Message = message, Data = data };
}

public sealed class PagedResponse<T>
{
    public IReadOnlyList<T> Items { get; init; } = [];
    public int PageNumber { get; init; }
    public int PageSize { get; init; }
    public int TotalRecords { get; init; }
    public int TotalPages { get; init; }

    public static PagedResponse<T> Create(IReadOnlyList<T> items, int pageNumber, int pageSize, int totalRecords) => new()
    {
        Items = items,
        PageNumber = pageNumber,
        PageSize = pageSize,
        TotalRecords = totalRecords,
        TotalPages = pageSize <= 0 ? 0 : (int)Math.Ceiling(totalRecords / (double)pageSize),
    };
}

/// <summary>Result of a command (create/update/delete). <see cref="SqlError"/> carries a safe error code, never raw SQL text.</summary>
public sealed class CommonResponseDto
{
    public bool IsSuccess { get; init; }
    public string Message { get; init; } = string.Empty;
    public Guid? Id { get; init; }
    public string? SqlError { get; init; }
}

/// <summary>Query-string paging parameters. Values are clamped by <see cref="Normalize"/>.</summary>
public class PagedRequest
{
    public const int DefaultPageSize = 20;
    public const int MaxPageSize = 100;

    public int PageNumber { get; set; } = 1;
    public int PageSize { get; set; } = DefaultPageSize;

    public (int PageNumber, int PageSize) Normalize() =>
        (Math.Max(1, PageNumber), PageSize <= 0 ? DefaultPageSize : Math.Min(PageSize, MaxPageSize));
}
