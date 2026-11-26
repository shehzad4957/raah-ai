using Raah.Client.Services;

namespace Raah.Client.Tests;

public sealed class ApiAddressTests
{
    private const string Host = "http://localhost:5000/";

    [Theory]
    [InlineData(null)]
    [InlineData("")]
    [InlineData("   ")]
    public void Unset_api_url_uses_the_client_origin(string? configured)
    {
        Assert.Equal(new Uri(Host), ApiAddress.Resolve(configured, Host));
    }

    [Theory]
    [InlineData("https://localhost:7273")]
    [InlineData("https://localhost:7273/")]
    public void Configured_api_url_is_used_with_a_trailing_slash(string configured)
    {
        var address = ApiAddress.Resolve(configured, Host);

        Assert.Equal("https://localhost:7273/", address.AbsoluteUri);
        Assert.Equal("https://localhost:7273/api/v1/auth/login", new Uri(address, "api/v1/auth/login").AbsoluteUri);
    }

    [Theory]
    [InlineData("localhost:7273")]
    [InlineData("/api")]
    [InlineData("ftp://localhost:7273")]
    public void Invalid_api_url_fails_instead_of_silently_falling_back(string configured)
    {
        Assert.Throws<InvalidOperationException>(() => ApiAddress.Resolve(configured, Host));
    }
}
