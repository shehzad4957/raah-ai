# Evaluation dataset v1

**Review status: DRAFT.** Labelled by the AI assistant from the captured page text on 2026-11-23. A human must check every label
(conditions, quotes, expected classifications) before any metric from this dataset is reported as final.

| File | Contents |
|---|---|
| `documents/*.html` + `manifest.json` | Five real DOEC GB criteria pages (general, engineering, medical, DVM/Pharm-D/BSc agriculture, NEST scholarships) with URL, capture time and SHA-256 |
| `opportunities.json` | Gold extraction per page (conditions with type/operator/value/unit/mandatory and a verbatim quote), scoring hints (name keywords, acceptable types, acceptable extra passages), plus three **synthetic** cases (`synthetic://` URLs, not real opportunities) that exercise Eligible, income, age, degree and expiry |
| `profiles.json` | Seven student profiles, including the brief's Ghanche demo student |
| `expected_eligibility.json` | Hand-derived classification for all 7 × 8 pairs, with written reasoning for the non-obvious ones |

Labelling choices (approved by the user on 2026-11-23):
- "Applicant must be a citizen of Gilgit-Baltistan" is labelled as a Domicile requirement.
- Deferral to university criteria is a mandatory unstructured (Other) requirement, so no real DOEC case can be "Eligible".
- The medical page's 65 % HSSC and 70 % foreign-examination routes are alternatives (OR).
- p5 (Matric only) vs Engineering is PotentiallyEligible: the HSSC result is missing, not failed (see reasoning).
- Informational lines (criteria may change, bond agreement, merit by elective subjects) are acceptable extras, not required conditions.

Run: `python -m app.evaluation.run --suite eligibility` (no LLM) · `--suite extraction --llm gold-replay` (self-check) ·
`--suite extraction --llm gemini` (Vertex AI: needs `GOOGLE_CLOUD_PROJECT`, `GOOGLE_CLOUD_LOCATION`, `LLM_MODEL` and
Application Default Credentials; spends credit).
