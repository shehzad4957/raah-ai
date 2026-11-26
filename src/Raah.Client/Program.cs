using Microsoft.AspNetCore.Components.Web;
using Microsoft.AspNetCore.Components.WebAssembly.Hosting;
using Raah.Client;
using Raah.Client.Interfaces;
using Raah.Client.Services;
using Raah.Client.State;

var builder = WebAssemblyHostBuilder.CreateDefault(args);
builder.RootComponents.Add<App>("#app");
builder.RootComponents.Add<HeadOutlet>("head::after");

// "ApiBaseUrl" (wwwroot/appsettings.{Environment}.json) points a separately started client at the API;
// the API must then allow this client's origin in Cors:AllowedOrigins. When unset, the API is the same origin.
var baseAddress = ApiAddress.Resolve(builder.Configuration["ApiBaseUrl"], builder.HostEnvironment.BaseAddress);

builder.Services.AddSingleton(new PublicHttp(new HttpClient { BaseAddress = baseAddress }));
builder.Services.AddSingleton<TokenStore>();
builder.Services.AddSingleton<AuthSession>();
builder.Services.AddSingleton(sp => new ApiHttp(new HttpClient(new AuthorizedHandler(sp.GetRequiredService<AuthSession>())
{
    InnerHandler = new HttpClientHandler(),
})
{
    BaseAddress = baseAddress,
}));

builder.Services.AddSingleton<IAuthApi, AuthApi>();
builder.Services.AddSingleton<IProfileApi, ProfileApi>();
builder.Services.AddSingleton<IRunsApi, RunsApi>();

await builder.Build().RunAsync();
