"""Education Context Layer (Gate 2a, D-043): loading, validation, and proof that moving the vocabulary out of code changed nothing."""

import re
import shutil
from datetime import timedelta
from pathlib import Path

import pytest

from app.agents.verification import DEFAULT_FRESHNESS
from app.context import CONTEXT_ROOT, ContextError, get_context, load_context
from app.context.validate import main as validate_main
from app.eligibility import geography
from app.relevance import filter as relevance
from app.schemas import enum_text
from app.schemas.enums import EducationLevel as L, OpportunityType as T
from app.workflow.runner import WorkflowLimits

AI_SERVICE = Path(__file__).resolve().parents[1]
REPO = AI_SERVICE.parent

# ---- Snapshots: the hard-coded values as they were in commit 29271ec, before Gate 2a ----------------------------------

BEFORE_LEVEL_SYNONYMS = {
    "matriculation": L.MATRIC, "ssc": L.MATRIC, "o level": L.MATRIC,
    "hssc": L.INTERMEDIATE, "fsc": L.INTERMEDIATE, "f sc": L.INTERMEDIATE,
    "fa": L.INTERMEDIATE, "ics": L.INTERMEDIATE, "i com": L.INTERMEDIATE,
    "icom": L.INTERMEDIATE, "a level": L.INTERMEDIATE, "higher secondary": L.INTERMEDIATE,
    "bachelor": L.BACHELORS, "bs": L.BACHELORS, "bsc": L.BACHELORS,
    "master": L.MASTERS, "ms": L.MASTERS, "msc": L.MASTERS,
    "m phil": L.MPHIL, "ph d": L.PHD, "doctorate": L.PHD,
}
BEFORE_TYPE_SYNONYMS = {"nomination": T.ADMISSION, "reserved seat": T.ADMISSION, "quota seat": T.ADMISSION, "stipend": T.SCHOLARSHIP}
BEFORE_FIELD_PHRASES = {
    "Computing": ("computer science", "computing", "software engineering", "information technology", "artificial intelligence",
                  "data science", "cyber security", "cybersecurity", "computer engineering", "bscs", "bsse", "bsit",
                  "bs cs", "bs se", "bs it", "bs ai", "computer sciences"),
    "Engineering": ("engineering", "bsc engineering", "b sc engineering"),
    "Medical and health": ("mbbs", "bds", "medical", "medicine", "dental", "pharm d", "pharmd", "pharmacy", "dpt",
                           "physiotherapy", "physical therapy", "nursing", "bsn", "dvm", "veterinary", "allied health"),
    "Agriculture": ("agriculture", "agricultural"),
    "Business": ("business administration", "bba", "mba", "commerce", "accounting", "management sciences"),
    "Law": ("llb", "law"),
}
BEFORE_POSTGRADUATE = ("master", "masters", "master s", "ms", "msc", "mphil", "m phil", "phd", "ph d", "doctoral",
                       "doctorate", "postgraduate", "post graduate", "graduate")
BEFORE_UNDERGRADUATE = ("undergraduate", "under graduate", "bachelor", "bachelors", "bachelor s", "bs", "bsc", "ba", "bba",
                        "mbbs", "bds", "intermediate", "hssc", "fsc", "matric", "first year")
BEFORE_POSTGRAD_LEVELS = {L.BACHELORS, L.MASTERS, L.MPHIL, L.PHD}
GB = "gilgit baltistan"
BEFORE_DISTRICT_REGION = {d: GB for d in ("gilgit", "hunza", "nagar", "ghizer", "gupis yasin", "skardu", "shigar", "kharmang",
                                          "roundu", "ghanche", "astore", "diamer", "darel", "tangir")}
BEFORE_PLACE_ALIASES = {"gb": GB, "g b": GB, "gilgit baltistan": GB, "northern areas": GB, "pakistani": "pakistan", "pk": "pakistan"}


def test_moved_vocabulary_is_identical_to_the_hard_coded_values() -> None:
    assert enum_text._LEVEL_SYNONYMS == BEFORE_LEVEL_SYNONYMS
    assert enum_text._TYPE_SYNONYMS == BEFORE_TYPE_SYNONYMS
    assert relevance.FIELD_PHRASES == BEFORE_FIELD_PHRASES  # order inside each tuple preserved too
    assert relevance.POSTGRADUATE_PHRASES == BEFORE_POSTGRADUATE
    assert relevance.UNDERGRADUATE_PHRASES == BEFORE_UNDERGRADUATE
    assert relevance._POSTGRAD_LEVELS == BEFORE_POSTGRAD_LEVELS
    assert geography._DISTRICT_REGION == BEFORE_DISTRICT_REGION
    assert geography._ALIASES == BEFORE_PLACE_ALIASES


def test_moved_limits_are_identical() -> None:
    assert DEFAULT_FRESHNESS == timedelta(days=7)
    assert WorkflowLimits().freshness == timedelta(days=7)
    assert WorkflowLimits().max_documents == 8
    assert WorkflowLimits(agent_timeout_seconds=1).freshness == timedelta(days=7)  # existing keyword construction still works


def test_lookups_behave_as_before() -> None:
    assert enum_text.parse_education_level("F.Sc") == L.INTERMEDIATE
    assert enum_text.parse_education_level("O-Levels") == L.MATRIC
    assert enum_text.parse_education_level("Diploma") == L.DIPLOMA
    assert enum_text.parse_education_level("Pre-medical") is None  # unknown stays unknown
    assert enum_text.parse_opportunity_type("Nominations") == T.ADMISSION
    assert geography.place_matches("Ghanche", "Gilgit-Baltistan")
    assert geography.place_matches("Pakistani", "Pakistan")
    assert not geography.place_matches("Chitral", "Gilgit-Baltistan")  # unlisted district never assumed
    assert relevance.fields_in("BS Computer Science admissions") == {"Computing"}


# ---- The real files ------------------------------------------------------------------------------------------------

def test_real_context_is_valid_and_reports_draft_files(capsys: pytest.CaptureFixture[str]) -> None:
    assert validate_main([]) == 0
    out = capsys.readouterr().out
    assert "VALID" in out
    assert "DRAFT (needs human review): regional-policies/gilgit-baltistan.yaml" in out
    assert get_context().draft_files == ("regional-policies/gilgit-baltistan.yaml",)


def test_never_inferred_rules_point_at_real_code_and_decisions() -> None:
    decisions = (REPO / "docs" / "DECISIONS.md").read_text(encoding="utf-8")
    for rule in get_context().policies.never_inferred:
        assert re.search(rf"^## {rule.decision} ", decisions, re.MULTILINE), rule.decision
        for path in rule.enforced_by:
            assert (AI_SERVICE / path).is_file(), path


def test_container_image_ships_the_context_folder() -> None:
    dockerfile = (AI_SERVICE / "Dockerfile").read_text(encoding="utf-8")
    assert "COPY education-context ./education-context" in dockerfile
    for ignore in (AI_SERVICE / ".dockerignore", AI_SERVICE / ".gcloudignore"):
        if ignore.exists():
            assert "education-context" not in ignore.read_text(encoding="utf-8")


# ---- Validation failures on crafted copies -------------------------------------------------------------------------

@pytest.fixture
def ctx_copy(tmp_path: Path) -> Path:
    root = tmp_path / "education-context"
    shutil.copytree(CONTEXT_ROOT, root)
    return root


def _edit(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    assert old in text, old
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


def _problems(root: Path) -> str:
    with pytest.raises(ContextError) as info:
        load_context(root)
    return "\n".join(info.value.problems)


def test_copy_is_valid(ctx_copy: Path) -> None:
    assert load_context(ctx_copy).level_synonyms == BEFORE_LEVEL_SYNONYMS


def test_same_word_for_two_levels_is_rejected(ctx_copy: Path) -> None:
    _edit(ctx_copy / "terminology/education-levels.yaml", "[Master, MS, MSc]", "[Master, MS, MSc, FSc]")
    assert "'FSc' is a synonym of both Intermediate and Masters" in _problems(ctx_copy)


def test_canonical_level_name_as_synonym_is_rejected(ctx_copy: Path) -> None:
    _edit(ctx_copy / "terminology/education-levels.yaml", "[Bachelor, BS, BSc]", "[Bachelor, BS, BSc, Masters]")
    assert "'Masters' is a level name itself" in _problems(ctx_copy)


def test_unknown_level_and_unknown_key_are_rejected(ctx_copy: Path) -> None:
    _edit(ctx_copy / "terminology/education-levels.yaml", "level: Diploma", "level: Associate")
    _edit(ctx_copy / "terminology/opportunity-types.yaml", "types:", "colour: green\ntypes:")
    problems = _problems(ctx_copy)
    assert "education-levels.yaml: levels.2.level" in problems
    assert "opportunity-types.yaml: colour: Extra inputs are not permitted" in problems


def test_two_letter_field_word_is_rejected(ctx_copy: Path) -> None:
    _edit(ctx_copy / "terminology/fields.yaml", "phrases: [llb, law]", "phrases: [llb, law, it]")
    assert "single-word phrase 'it' is too short" in _problems(ctx_copy)


def test_field_family_must_match_source_registry(ctx_copy: Path) -> None:
    _edit(ctx_copy / "terminology/fields.yaml", "name: Law", "name: Legal studies")
    assert "differ from the source registry" in _problems(ctx_copy)


def test_phrase_in_both_stages_is_rejected(ctx_copy: Path) -> None:
    _edit(ctx_copy / "terminology/study-stages.yaml", "mbbs, bds, intermediate", "mbbs, bds, msc, intermediate")
    problems = _problems(ctx_copy)
    assert "stage phrases: listed more than once: msc" in problems


def test_postgraduate_word_listed_as_undergraduate_is_rejected(ctx_copy: Path) -> None:
    _edit(ctx_copy / "terminology/study-stages.yaml", "mbbs, bds, intermediate", "mbbs, bds, doctorate, intermediate")
    _edit(ctx_copy / "terminology/study-stages.yaml", "doctoral,\n                      doctorate,", "doctoral,\n                     ")
    assert "'doctorate' is listed as undergraduate but names the level PhD" in _problems(ctx_copy)


def test_place_defined_twice_is_rejected(ctx_copy: Path) -> None:
    (ctx_copy / "regional-policies/other.yaml").write_text(
        "schemaVersion: 1\nkind: region\nreviewStatus: draft\nprovenance: test\nname: Other\ndistricts: [Hunza]\n", encoding="utf-8")
    assert "place 'Hunza' is defined in both" in _problems(ctx_copy)


def test_reviewed_without_date_is_rejected(ctx_copy: Path) -> None:
    _edit(ctx_copy / "operational/policies.yaml", "reviewedOn: 2026-11-24\n", "")
    assert "reviewStatus 'reviewed' needs reviewedOn" in _problems(ctx_copy)


def test_out_of_range_policy_value_is_rejected(ctx_copy: Path) -> None:
    _edit(ctx_copy / "operational/policies.yaml", "freshnessDays: 7", "freshnessDays: 0")
    assert "freshnessDays: Input should be greater than or equal to 1" in _problems(ctx_copy)


def test_missing_stray_and_unsafe_files_are_rejected(ctx_copy: Path) -> None:
    (ctx_copy / "terminology/place-aliases.yaml").unlink()
    (ctx_copy / "terminology/extra.yml").write_text("a: 1\n", encoding="utf-8")
    _edit(ctx_copy / "terminology/fields.yaml", "schemaVersion: 1", "schemaVersion: !!python/object/apply:os.system [echo]")
    problems = _problems(ctx_copy)
    assert "terminology/place-aliases.yaml: missing" in problems
    assert "terminology/extra.yml: not a recognised context file" in problems
    assert "terminology/fields.yaml: unreadable (ConstructorError)" in problems  # safe_load refuses Python object tags


def test_validator_cli_reports_problems_with_exit_code_1(ctx_copy: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _edit(ctx_copy / "terminology/fields.yaml", "phrases: [llb, law]", "phrases: [llb, law, law]")
    assert validate_main(["--root", str(ctx_copy)]) == 1
    assert "INVALID" in capsys.readouterr().out


def test_dotnet_lookback_covers_every_allowed_freshness_window() -> None:
    """The freshness policy lives only in the context; .NET must never send fewer records than the policy could keep (Gate 2b)."""
    from app.context.models import OperationalPoliciesFile

    max_days = next(m.le for m in OperationalPoliciesFile.model_fields["freshness_days"].metadata if hasattr(m, "le"))
    processor = (REPO / "src" / "Raah.Infrastructure" / "Runs" / "RunProcessor.cs").read_text(encoding="utf-8-sig")
    match = re.search(r"CachedRecordsLookback = TimeSpan\.FromDays\((\d+)\)", processor)
    assert match, "RunProcessor.CachedRecordsLookback not found"
    assert int(match.group(1)) >= max_days
    assert "TimeSpan.FromDays(7)" not in processor  # no second copy of the 7-day policy
