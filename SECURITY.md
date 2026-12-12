# Security Policy

## Reporting a vulnerability

Please **do not open a public issue** for security problems.

Report vulnerabilities privately through GitHub:
**Security → Report a vulnerability** on this repository (private vulnerability reporting).

Include a description, the affected component (AI service, API, client, deployment), steps to reproduce and the
potential impact. You will receive an acknowledgement, and fixes will be coordinated before any public disclosure.

## Scope

In scope: code in this repository — the Python AI service, the ASP.NET Core API, the Blazor client and the deployment
definitions. Particularly relevant areas:

- Authentication and token handling (JWT, refresh-token rotation)
- Access control on profiles and runs (owner-only)
- Server-side request forgery or allowlist bypass in `ai-service/app/tools/safe_fetch.py`
- Prompt injection through fetched pages or documents
- Exposure of student data or secrets in logs, responses or prompts

## Handling secrets

This repository contains **no credentials**. Secrets are supplied at runtime:

- Local development: .NET user-secrets and the git-ignored `ai-service/.env` (template: `ai-service/.env.example`)
- Google Cloud: Secret Manager, and attached service accounts for Vertex AI (no key files)

If you find a credential committed to this repository, report it as a vulnerability.

## Security design

The implemented controls (password hashing, JWT validation, rate limiting, SSRF protection, prompt-injection fencing,
consent and data minimisation) are documented in [docs/SECURITY.md](docs/SECURITY.md).
