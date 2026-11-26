using System.Runtime.CompilerServices;
using System.Text.Json;
using Microsoft.AspNetCore.Hosting;
using Microsoft.AspNetCore.Mvc.Testing;
using Microsoft.AspNetCore.TestHost;
using Microsoft.Data.SqlClient;
using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.DependencyInjection.Extensions;
using Raah.Application.Common;
using Raah.Infrastructure.Persistence;

namespace Raah.Api.IntegrationTests.Infrastructure;

/// <summary>
/// Hosts the real API against the local SQL Server test database. The database is dropped and re-migrated
/// once per test run; a guard ensures this can only ever target "RaahAi_Test".
/// </summary>
public sealed class RaahApiFactory : WebApplicationFactory<Program>, IAsyncLifetime
{
    public const string TestDatabaseName = "RaahAi_Test";
    public const string TestSigningKey = "integration-test-jwt-signing-key-0123456789abcdef";

    public static string ConnectionString =>
        Environment.GetEnvironmentVariable("RAAH_TEST_CONNECTION")
        ?? $"Server=.;Database={TestDatabaseName};Trusted_Connection=True;TrustServerCertificate=True";

    public FakeAiServiceClient AiService { get; } = new();

    protected override void ConfigureWebHost(IWebHostBuilder builder)
    {
        builder.UseEnvironment("Testing");
        // Static web assets (the Blazor client) are only wired automatically in Development.
        builder.UseStaticWebAssets();
        builder.UseSetting("ConnectionStrings:Default", ConnectionString);
        builder.UseSetting("AiService:BaseUrl", "http://localhost:65530");
        builder.UseSetting("AiService:ApiKey", "integration-test-service-key-0123456789");
        builder.UseSetting("Jwt:SigningKey", TestSigningKey);
        builder.UseSetting("RateLimiting:AuthPermitLimit", "1000");
        builder.UseSetting("RateLimiting:RunsPermitLimit", "1000");
        builder.ConfigureTestServices(services =>
        {
            services.RemoveAll<IAiServiceClient>();
            services.AddSingleton<IAiServiceClient>(AiService);
        });
    }

    public async Task InitializeAsync()
    {
        var database = new SqlConnectionStringBuilder(ConnectionString).InitialCatalog;
        if (!string.Equals(database, TestDatabaseName, StringComparison.OrdinalIgnoreCase))
        {
            throw new InvalidOperationException($"Refusing to reset database '{database}'. Integration tests may only use '{TestDatabaseName}'.");
        }

        var options = new DbContextOptionsBuilder<RaahDbContext>().UseSqlServer(ConnectionString).Options;
        await using var db = new RaahDbContext(options);
        await db.Database.EnsureDeletedAsync();
        await db.Database.MigrateAsync();
    }

    public new Task DisposeAsync() => base.DisposeAsync().AsTask();
}

[CollectionDefinition(Name)]
public sealed class ApiCollection : ICollectionFixture<RaahApiFactory>
{
    public const string Name = "api";
}

public sealed class FakeAiServiceClient : IAiServiceClient
{
    public bool Available { get; set; }

    /// <summary>Given the run request JSON, returns the NDJSON lines the fake AI service streams back.</summary>
    public Func<JsonDocument, IEnumerable<string>> Script { get; set; } = _ => [];

    public List<JsonDocument> Requests { get; } = [];

    public Task<AiServiceInfo> GetInfoAsync(CancellationToken cancellationToken) =>
        Available
            ? Task.FromResult(new AiServiceInfo("raah-ai-service", "0.1.0", "gemini", LlmConfigured: false))
            : throw new DependencyUnavailableException("The AI service is currently unavailable.");

    public async IAsyncEnumerable<AiRunStreamLine> StreamRunAsync(string runRequestJson, [EnumeratorCancellation] CancellationToken cancellationToken)
    {
        var request = JsonDocument.Parse(runRequestJson);
        lock (Requests)
        {
            Requests.Add(request);
        }

        foreach (var line in Script(request))
        {
            await Task.Yield();
            using var doc = JsonDocument.Parse(line);
            var root = doc.RootElement;
            yield return new AiRunStreamLine(root.GetProperty("type").GetString()!,
                root.TryGetProperty("data", out var data) ? data.Clone() : null,
                root.TryGetProperty("message", out var message) ? message.GetString() : null);
        }
    }
}
