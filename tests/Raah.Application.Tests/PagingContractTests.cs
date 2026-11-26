using Raah.Contracts.DTOs.Common;

namespace Raah.Application.Tests;

public sealed class PagingContractTests
{
    [Theory]
    [InlineData(0, 20, 0)]
    [InlineData(1, 20, 1)]
    [InlineData(20, 20, 1)]
    [InlineData(21, 20, 2)]
    [InlineData(101, 10, 11)]
    public void Total_pages_rounds_up(int totalRecords, int pageSize, int expectedPages)
    {
        var page = PagedResponse<int>.Create([], 1, pageSize, totalRecords);

        Assert.Equal(expectedPages, page.TotalPages);
    }

    [Theory]
    [InlineData(0, 0, 1, PagedRequest.DefaultPageSize)]
    [InlineData(-3, 500, 1, PagedRequest.MaxPageSize)]
    [InlineData(4, 15, 4, 15)]
    public void Paging_request_is_clamped(int pageNumber, int pageSize, int expectedNumber, int expectedSize)
    {
        var (number, size) = new PagedRequest { PageNumber = pageNumber, PageSize = pageSize }.Normalize();

        Assert.Equal(expectedNumber, number);
        Assert.Equal(expectedSize, size);
    }
}
