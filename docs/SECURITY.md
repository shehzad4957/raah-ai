# Security and Ethics

## Implemented ✅
- AI service requires `X-Service-Key` (constant-time compare) on all routes except `/health`; refuses to start with a key < 32 chars.
- .NET refuses to start without `AiService:ApiKey` (options validated on start).
- AI service rejects request bodies above `MAX_REQUEST_BYTES` (413).
- Unexpected exceptions return a generic 500 without internal details; unknown API routes return JSON 404.
- Secrets: service key and JWT signing key in .NET user-secrets; service key in git-ignored `ai-service/.env`; `.gitignore` covers env files, keys, credentials.
- **Authentication (custom, no ASP.NET Core Identity):** PBKDF2-HMAC-SHA256, 600,000 iterations, 16-byte random salt, versioned hash format,
  constant-time comparison; generic login error and a dummy hash check for unknown emails (no account enumeration by message or timing).
- **JWT:** HS256 only (`ValidAlgorithms` pinned), issuer/audience/lifetime/signing key validated, 30 s clock skew, 15-min lifetime,
  inbound claim mapping off. Signing key ≥ 32 chars, required at startup.
- **Refresh tokens:** 256-bit random, only SHA-256 stored, 7-day expiry, rotated on every use; presenting a rotated token revokes the
  whole token family; logout revokes; deactivated users cannot refresh.
- **Rate limiting:** fixed window per client IP on register/login/refresh (default 10/min) → 429 envelope.
- 401/403 responses use the standard envelope without leaking token details.

- **Safe fetching / SSRF (`ai-service/app/tools/safe_fetch.py`):** only exact allowlisted hosts, http(s), default ports, no credentials;
  every resolved address must be globally routable (loopback, RFC 1918, link-local incl. 169.254.169.254 metadata, CGNAT, IPv4-mapped IPv6,
  multicast refused); redirects followed manually (max 3) with each hop re-validated; robots.txt per RFC 9309 (4xx → allowed, 5xx/unreachable →
  disallow all); ≥ 1 s between requests per host; 3 MB HTML / 15 MB PDF caps enforced while streaming; PDF magic-byte check; generic User-Agent.
  **Residual risk:** DNS is resolved for validation and again by the HTTP client (rebinding window); limited to allowlisted government hosts.
- **Prompt injection (extraction):** source text is fenced between `BEGIN/END_UNTRUSTED_SOURCE` with marker text inside the content neutralised;
  the instruction (ADK `static_instruction`, never templated) declares the content untrusted; output is schema-validated and converted by code;
  the extraction agent has no tools and cannot act on instructions in a document. OCR prompt likewise treats the page as data.
- **Search URLs:** only grounding-metadata URLs are used; redirect resolution touches only `vertexaisearch.cloud.google.com` and reads no body.
- **Google credentials (D-032):** Gemini is reached only through Vertex AI with Application Default Credentials; the AI service has
  no Gemini API key setting, and explicit project/location make the SDK ignore any API key in the environment. Locally ADC is the
  developer's gcloud login file (outside the repository); on Cloud Run it will be an attached least-privilege service account
  (`roles/aiplatform.user`), never a key file. `/v1/info` reports only configuration completeness and whether credentials were
  found, never their contents; credential errors are logged and recorded by type and status code only. Unit tests replace
  `google.auth.default` and clear Google environment variables, so no test can use real credentials.

## Planned
- **Uploads (if added):** PDF only, size cap, magic-byte check, generated filenames.
- **Untrusted content:** fetched pages/PDFs delimited in prompts and never followed as instructions; tools cannot be triggered by content.
- **Consent and minimisation:** explicit consent before sending profile data to Gemini (on Vertex AI); only required fields sent; no names/emails/phone.
- **Implemented (Phase 9):** per-user rate limit on `POST runs` (default 5 per 10 min); explicit AI-processing consent required per run
  (400 otherwise) and recorded on the profile; request text redacted of emails and 10+-digit phone numbers before storage and before it
  reaches the AI service; profiles and runs owner-only (user id from claims; other users' runs → 404); the AI-service payload contains no
  names/emails (Python schema forbids extra fields); AI stream errors are shown as generic messages, details stay in server logs.
- Per-run caps on LLM calls and fetches (Python limits: 6 documents, 3 search queries, 10 OCR pages, 240 s per agent, 10 min per run).
- **Privacy:** stored request text redacted of obvious contact details; no student values or secrets in logs.
- **Honesty:** recommendations are not admission decisions; the system never submits applications.
