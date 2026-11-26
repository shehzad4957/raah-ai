using Raah.Api.Infrastructure;
using Raah.Application;
using Raah.Infrastructure;

var builder = WebApplication.CreateBuilder(args);

if (!builder.Environment.IsDevelopment())
{
    builder.Logging.ClearProviders();
    builder.Logging.AddJsonConsole(o => o.IncludeScopes = true);
}

builder.Services.AddApplication();
builder.Services.AddInfrastructure(builder.Configuration);
builder.Services.AddApiPresentation();
builder.Services.AddRaahAuthentication(builder.Configuration);
builder.Services.AddRaahCors(builder.Configuration);

// Swagger (Swashbuckle) — the single OpenAPI generator for this API; UI exposed in Development only.
builder.Services.AddEndpointsApiExplorer();
builder.Services.AddRaahSwagger();

var app = builder.Build();

app.UseExceptionHandler();
app.UseStatusCodePages();

if (app.Environment.IsDevelopment())
{
    app.UseSwagger();
    app.UseSwaggerUI(o =>
    {
        o.SwaggerEndpoint("/swagger/v1/swagger.json", "RAAH AI API v1");
        o.DocumentTitle = "RAAH AI API";
    });
    app.UseWebAssemblyDebugging();
}
else
{
    app.UseHsts();
    app.UseHttpsRedirection();
}

app.UseBlazorFrameworkFiles();
app.UseStaticFiles();
app.UseRouting();
app.UseCors();
app.UseRateLimiter();
app.UseAuthentication();
app.UseAuthorization();

app.MapControllers();
app.MapHealthEndpoints();

// Unknown API routes must return a JSON 404, not the SPA shell.
app.MapFallback("/api/{**path}", ApiFallback.NotFound);
app.MapFallbackToFile("index.html");

app.Run();

public partial class Program;