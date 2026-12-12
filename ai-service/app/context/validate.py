"""Validates the Education Context Layer files. Exit code 0 = valid, 1 = invalid (usable in CI and before a commit).

    .venv\\Scripts\\python -m app.context.validate [--root PATH]
"""

import argparse
import sys
from pathlib import Path

from app.context.loader import CONTEXT_ROOT, ContextError, load_context


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate the RAAH education context files.")
    parser.add_argument("--root", type=Path, default=CONTEXT_ROOT, help="context folder (default: ai-service/education-context)")
    args = parser.parse_args(argv)
    try:
        context = load_context(args.root)
    except ContextError as exc:
        print(f"INVALID: {len(exc.problems)} problem(s) in {args.root}")
        for problem in exc.problems:
            print(f"  - {problem}")
        return 1
    print(f"VALID: {args.root}")
    print(f"  education-level synonyms: {len(context.level_synonyms)}; opportunity-type synonyms: {len(context.type_synonyms)}")
    print(f"  field families: {len(context.field_phrases)} ({sum(len(p) for p in context.field_phrases.values())} phrases); "
          f"stage phrases: {len(context.undergraduate_phrases)} undergraduate, {len(context.postgraduate_phrases)} postgraduate")
    print(f"  place names: {len(context.place_aliases)}; districts: {len(context.district_region)}")
    print(f"  freshness: {context.freshness.days} days; documents per run: {context.max_documents_per_run}; "
          f"never-inferred rules: {len(context.policies.never_inferred)}")
    for name in context.draft_files:
        print(f"  DRAFT (needs human review): {name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
