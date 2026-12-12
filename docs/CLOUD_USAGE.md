# Google Cloud Usage

Status: **Project created and linked to billing (2026-11-26).** No deployable resources (Cloud Run services, images, secrets) exist yet.

| Item | Value |
|---|---|
| Project | `starry-diode-414116` ("Raah AI") |
| Billing account | `010465-6CAACC-062475` (Buildathon credit account, USD), billing enabled |
| Default region | `us-central1` (gcloud default for Cloud Run / Artifact Registry) |
| Gemini access | Vertex AI (`aiplatform.googleapis.com`) with Application Default Credentials, location `global`, model `gemini-3.5-flash` (D-032). The Gemini API key route (`generativelanguage.googleapis.com`) is not used and not enabled. Code implemented and tested offline 2026-11-26; no live Vertex AI call made yet. |
| Budget alert | Created 2026-11-26 — see below |

Enabled for Raah (2026-11-26): `aiplatform`, `run`, `cloudbuild`, `artifactregistry`, `secretmanager`, `billingbudgets` (`.googleapis.com`; `billingbudgets` is needed to manage budgets via gcloud).
Enabled automatically as dependencies: `containerregistry`, `iam`, `iamcredentials`, `pubsub`. The remaining enabled APIs are project defaults.

| Service | Purpose |
|---|---|
| Gemini on Vertex AI | Agent reasoning, structured extraction, OCR of scanned pages, Google Search grounding for discovery |
| Cloud Run | `raah-web` (API + Blazor), `raah-ai` (AI service, not publicly invocable) |
| Cloud Build / Artifact Registry | Build images without local Docker |
| Secret Manager | Service key, DB connection string |
| Database hosting | SQL Server (decision D-002); hosting option chosen at Phase 12 with cost estimate |

## Budget alert

Verified with `gcloud billing budgets list --billing-account=010465-6CAACC-062475` on 2026-11-26.

| Setting | Value |
|---|---|
| Budget ID | `billingAccounts/010465-6CAACC-062475/budgets/8cf2afbf-369d-4e7f-b87d-5d25dfc1f5d2` |
| Display name | `Raah AI - 2 USD alert` |
| Amount | 2 USD per calendar month |
| Scope | Project `starry-diode-414116` only (`projects/140416044456`) |
| Credits | `EXCLUDE_ALL_CREDITS` — measures gross usage before Buildathon credits, so alerts fire on real consumption |
| Thresholds | 50% ($1.00), 90% ($1.80), 100% ($2.00) of current (actual) spend |
| Recipients | Billing account default recipients (Billing Admins/Users); no Pub/Sub or custom channels |

A budget only alerts; it does not cap or stop spending.

## Current state: OFFLINE (2026-11-26)

Taken offline at the user's request. Cloud Run services `shadraah`, `raah-web`, `raah-ai` deleted (public URL returns 404, verified);
Cloud SQL `raah-sql` **stopped** (activation policy `NEVER`, data kept, only storage billed). Images, secrets, service accounts,
VPC and jobs kept. Service definitions and IAM policies saved in `deploy/services/`.

- Redeploy: `.\deploy\redeploy.ps1` (starts SQL, deploys `raah-ai` then `shadraah`, restores IAM; same URL)
- Take offline again: `.\deploy\undeploy.ps1`

## Deployed resources (2026-11-26, demo day: run 24 h, then shut down) — as last deployed

| Resource | Details |
|---|---|
| **App (public, use this)** | **https://shadraah-140416044456.us-central1.run.app** — Cloud Run `shadraah` (image `raah-web:v3`), same settings as `raah-web`. A short `shadraah.web.app` (Firebase Hosting) was considered and declined by the user; `shadraah.run.app` is not possible (Google always adds project number and region) |
| App (first service, superseded) | https://raah-web-140416044456.us-central1.run.app — Cloud Run `raah-web` (API + Blazor), SA `raah-web-sa`, Direct VPC egress (all traffic), max 1 instance (in-memory run queue, D-036), CPU always allocated while running, scales to zero |
| AI service (internal) | `raah-ai` — https://raah-ai-140416044456.us-central1.run.app, ingress **internal only** (404 from the internet, verified), SA `raah-ai-sa` (`roles/aiplatform.user`), service key from Secret Manager, extraction thinking MEDIUM, $0.75 run cap |
| Database | Cloud SQL `raah-sql`, SQL Server 2022 Express, `db-custom-1-3840`, 10 GB SSD (no auto-growth), **private IP only** (`10.62.48.3`), encrypted connections only, deletion protection, daily backup. DB `RaahAi`, login `raah_app` (db_owner on `RaahAi` only) |
| Network | `default` VPC; private services range `raah-sql-private-range` (`10.62.48.0/20`); Private Google Access on the us-central1 subnet |
| Secrets | `raah-sql-root-password`, `raah-sql-app-password`, `raah-db-connection`, `raah-service-key`, `raah-jwt-signing-key` (generated, never printed; each readable only by the service account that needs it) |
| Jobs | `raah-migrate` (EF migrations bundle, ran OK), `raah-sqladmin` (one-off grant script, ran OK) |
| Images | Artifact Registry `raah` (us-central1): `raah-web:v1`, `raah-web:v2` (live), `raah-ai:v1`, `raah-migrate:v1`, `raah-sqladmin:v1` |
| Fix (v2) | v1 stuck on "Loading": the hosted Release publish left the `#[.{fingerprint}]` placeholder in index.html, so the browser got 404 for `_framework/blazor.webassembly`. v2 disables WASM asset fingerprinting (`WasmFingerprintAssets=false`) and uses a plain script tag; all boot files verified 200 in production |
| Budget | $5 alert (50/90/100 %), usage before credits |

Verified from the internet: `/health` Healthy, `/health/ready` database Healthy + aiService Healthy, Blazor app served, register/login/me
work (test account `smoke-test-20261126@example.com`). Known limitations: `TrustServerCertificate=True` for the Cloud SQL connection
(private network only); `raah_app` is db_owner (needed for migrations); the default network's SSH/RDP firewall rules still exist (no VMs).

## Gemini pricing and lifecycle (used for estimates; D-039)

| Item | Value | Status |
|---|---|---|
| Input, Standard PayGo, global | $1.50 / 1M tokens | Confirmed via search results of the [pricing page](https://cloud.google.com/gemini-enterprise-agent-platform/generative-ai/pricing), 2026-11-26; direct check of the live page pending (user) |
| Output incl. thinking, Standard PayGo, global | $9.00 / 1M tokens | Confirmed via search results of the [pricing page](https://cloud.google.com/gemini-enterprise-agent-platform/generative-ai/pricing), 2026-11-26; direct check of the live page pending (user) |
| Non-global (regional / multi-region) | about 10% more | Reason to keep `global` |
| Grounding with Google Search | 5,000 queries/month free, then $14 / 1,000 | From search results; unverified |
| `gemini-3.5-flash` lifecycle | Released 2026-05-19; retirement "May 19, 2027 or later"; no replacement listed | Verified on the [model versions page](https://docs.cloud.google.com/vertex-ai/generative-ai/docs/learn/model-versions), 2026-11-26 |
| Standard PayGo locations | `global`, `us`, `eu` | Verified on the [Gemini 3.5 Flash model page](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/gemini/3-5-flash) |

Cost controls in code: per-operation thinking levels, per-run usage ledger (input / output / thinking / tool-use tokens, failed
attempts counted as possibly billed), hard cap $0.75 per run checked before every call, `ai_usage` step in each run's trace.

Live usage so far: Gate 3b connectivity call, 2026-11-26 — 7 input, 1 output, 98 thinking tokens, about $0.0009.

## Credit redemption proof checklist
- [ ] Credits redeemed on the Buildathon billing account
- [ ] Billing screenshot showing credit
- [ ] Project linked to that billing account
- [ ] Gemini usage visible in console
- [ ] Cloud Run URLs recorded

## Actual usage evidence
None yet.
