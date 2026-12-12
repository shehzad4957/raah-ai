# Education Context Layer — files

Reviewed, version-controlled meaning the AI service uses for deterministic decisions (D-043). Design: `docs/CONTEXT_ARCHITECTURE.md`.

| File | Used by | What it decides |
|---|---|---|
| `terminology/education-levels.yaml` | `app/schemas/enum_text.py` | Which words name a level ("FSc" = Intermediate) |
| `terminology/opportunity-types.yaml` | `app/schemas/enum_text.py` | Which words name a type ("nomination" = Admission) |
| `terminology/fields.yaml` | `app/relevance/filter.py`, source registry field names | Field families and their phrases |
| `terminology/study-stages.yaml` | `app/relevance/filter.py` | Undergraduate vs postgraduate wording |
| `terminology/place-aliases.yaml` | `app/eligibility/geography.py` | Other names for places ("Pakistani" = Pakistan) |
| `regional-policies/*.yaml` | `app/eligibility/geography.py` | A region, its aliases and districts (domicile/region matching) |
| `operational/policies.yaml` | workflow runner, verification | Freshness window, documents per run, rules that are never inferred |

## Rules
- **Never invent content.** Every entry must come from an official source or from behaviour already approved in `docs/DECISIONS.md`;
  write that in `provenance`. Scholarships, universities and deadlines do not belong here (they are runtime data in SQL Server).
- `reviewStatus: draft` until a person has checked the content against its source; then `reviewed` with `reviewedOn`.
  Draft files are still used, and the validator lists them.
- One word, one meaning: the loader rejects a synonym used for two levels, a phrase in two fields or two stages, a place in two regions,
  unknown keys, unknown enum values, two-letter single-word field phrases and any YAML or JSON file it does not recognise.
- A change here changes eligibility and relevance decisions. Run the validator and the full test suite before committing:

```
cd ai-service
.\.venv\Scripts\python -m app.context.validate
.\.venv\Scripts\python -m pytest
.\.venv\Scripts\python -m app.evaluation.run --suite eligibility     # no AI calls; must stay at 0 false-eligible
```

The service loads these files at start-up and refuses to start if they are invalid (fail closed).
