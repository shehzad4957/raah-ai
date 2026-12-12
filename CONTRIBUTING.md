# Contributing

Thanks for your interest in RAAH AI. Issues and pull requests are welcome.

## Before you start

- For anything beyond a small fix, open an issue first to discuss the change.
- Read [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — the component boundaries matter:
  - the browser talks only to the .NET API;
  - the Python AI service never accesses the database;
  - eligibility rules live only in `ai-service/app/eligibility/` and are plain Python, never LLM decisions.

## Project rules

- **Never fabricate data.** Opportunities, requirements, deadlines and URLs must come from official sources with evidence;
  unknown values stay `null`.
- **No secrets in code or config files.** Use .NET user-secrets or `ai-service/.env` (see `.env.example`).
- **Schema changes only through EF Core migrations**, with the generated SQL reviewed.
- **No new dependencies** without explaining why existing ones are not enough.

## Development workflow

1. Fork the repository and create a branch from `main`.
2. Follow the setup in the [README](README.md).
3. Keep changes small and focused; follow existing naming and structure.
4. Add tests for new behaviour. Eligibility and verification changes need thorough unit tests — false "eligible"
   results are the most important failure to prevent.
5. Run the test suites and make sure they pass:
   ```powershell
   dotnet test Raah.slnx
   cd ai-service; .\.venv\Scripts\python -m pytest
   ```
   Unit tests use fake models and transports — they must not call the network or Gemini.
6. Update the relevant document in `docs/` if behaviour changes.
7. Open a pull request describing what changed, why, and how it was tested.

## Reporting security issues

See [SECURITY.md](SECURITY.md) — please report vulnerabilities privately.
