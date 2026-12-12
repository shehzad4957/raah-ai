# RAAH web (ASP.NET Core API + hosted Blazor WebAssembly client) for Cloud Run.
# Secrets (connection string, JWT key, AI service key) come from Secret Manager as environment variables at runtime.
FROM mcr.microsoft.com/dotnet/sdk:10.0 AS build
WORKDIR /src
COPY Directory.Build.props Raah.slnx ./
COPY src/ src/
RUN dotnet publish src/Raah.Api/Raah.Api.csproj -c Release -o /out

FROM mcr.microsoft.com/dotnet/aspnet:10.0
WORKDIR /app
COPY --from=build /out .
# The aspnet image listens on 8080 (ASPNETCORE_HTTP_PORTS) and provides the non-root "app" user.
ENV ASPNETCORE_ENVIRONMENT=Production
USER $APP_UID
ENTRYPOINT ["dotnet", "Raah.Api.dll"]
