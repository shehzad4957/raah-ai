---
name: security-review
description: Use when touching Raah AI authentication, authorization, uploads, secrets, service-to-service calls, URL handling, logging of user data, or before deployment.
---

# Security review (Raah AI)

## Purpose
Keep security controls in `docs/SECURITY.md` true in the code.

## When to use
Auth/token code, permission changes, file upload, AI service boundary, configuration/secrets, logging, deployment, end of Phase 2/3/6.

## Required context
`docs/SECURITY.md`, the diff under review, `appsettings*.json`, `.env.example`.

## Checklist
- Auth: token validation parameters complete; refresh rotation + reuse detection; deactivated users blocked; generic login errors; rate limits.
- Authorization: every non-public endpoint `[Authorize]`; sensitive ones permission-gated; ownership enforced in queries; no user id from client input.
- Uploads: size limit, MIME + magic bytes, sanitized/generated filenames, stored outside web root, hash recorded.
- AI boundary: `X-Service-Key` required, constant-time compare, request size limits, storage refs restricted to the configured root/bucket.
- Prompt injection: document text delimited and untrusted; tools read-only; mutations only via confirmed API calls.
- URLs: https only, no private/loopback hosts, not fetched server-side.
- Secrets: none in source, appsettings, docs, logs, or git history; `.gitignore` covers env files.
- Logging: no passwords, tokens, keys, document text, profile values.
- Errors: no stack traces or SQL text to clients.

## Workflow
1. Read the diff and affected config. 2. Walk the checklist. 3. Grep for secrets (`key`, `password`, `connectionstring`, `Bearer`). 4. Add tests for any gap fixed.
5. Record residual risks in SECURITY.md.

## Common mistakes
Weakening validation "temporarily"; CORS `*` with credentials; logging request bodies; trusting the AI service's echo of user ids.
