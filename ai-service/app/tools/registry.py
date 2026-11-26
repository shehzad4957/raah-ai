"""Catalogue of agent tools: name, owning agent, typed input/output and whether it calls the LLM.

This is the single place that states which agent may use which tool. Implementations are bound to these
specs in Phases 4-8; the orchestrator refuses tools that are not registered here.
"""

from dataclasses import dataclass

from pydantic import BaseModel

from app.schemas.common import ApiModel
from app.schemas.eligibility import EligibilityEvaluation
from app.schemas.enums import AgentName
from app.schemas.extraction import SourceText
from app.schemas.opportunity import ExtractedOpportunity, OpportunityRecord
from app.schemas.plan import ApplicationTask, LlmPlanText
from app.schemas.profile import StudentProfile
from app.schemas.tools import FetchRequest, PageText, PdfText, SearchQuery, SearchResults
from app.schemas.verification import VerificationResult


class VerifyInput(ApiModel):
    extracted: ExtractedOpportunity
    documents: list[SourceText]


class EligibilityInput(ApiModel):
    profile: StudentProfile
    record: OpportunityRecord


class ChecklistInput(ApiModel):
    record: OpportunityRecord
    evaluation: EligibilityEvaluation


class ChecklistOutput(ApiModel):
    tasks: list[ApplicationTask]


@dataclass(frozen=True)
class ToolSpec:
    name: str
    agent: AgentName
    description: str
    input_model: type[BaseModel]
    output_model: type[BaseModel]
    uses_llm: bool
    # No tool may change student data or submit anything; kept explicit so a future tool cannot slip in silently.
    mutates_external_state: bool = False


TOOLS: tuple[ToolSpec, ...] = (
    ToolSpec(
        name="search_official_sources",
        agent=AgentName.DISCOVERY,
        description="Search the web via Gemini Google Search grounding; hits are resolved and marked official only if on the allowlist.",
        input_model=SearchQuery,
        output_model=SearchResults,
        uses_llm=True,
    ),
    ToolSpec(
        name="fetch_official_page",
        agent=AgentName.DISCOVERY,
        description="Safely fetch an allowlisted HTML page and return its text sections and links.",
        input_model=FetchRequest,
        output_model=PageText,
        uses_llm=False,
    ),
    ToolSpec(
        name="get_pdf_text",
        agent=AgentName.EXTRACTION,
        description="Safely fetch an allowlisted PDF and extract text per page; pages without text are flagged for OCR.",
        input_model=FetchRequest,
        output_model=PdfText,
        uses_llm=False,
    ),
    ToolSpec(
        name="ocr_scanned_pages",
        agent=AgentName.EXTRACTION,
        description="OCR only the pages flagged needs_ocr, using Gemini multimodal input.",
        input_model=PdfText,
        output_model=PdfText,
        uses_llm=True,
    ),
    ToolSpec(
        name="extract_opportunity",
        agent=AgentName.EXTRACTION,
        description="Gemini structured output over one delimited source document; converted deterministically into ExtractedOpportunity.",
        input_model=SourceText,
        output_model=ExtractedOpportunity,
        uses_llm=True,
    ),
    ToolSpec(
        name="verify_opportunity",
        agent=AgentName.VERIFICATION,
        description="Run deterministic evidence, domain, date, expiry and conflict checks and derive the verification status.",
        input_model=VerifyInput,
        output_model=VerificationResult,
        uses_llm=False,
    ),
    ToolSpec(
        name="evaluate_eligibility",
        agent=AgentName.ELIGIBILITY,
        description="Deterministically evaluate the requirement tree against the student profile.",
        input_model=EligibilityInput,
        output_model=EligibilityEvaluation,
        uses_llm=False,
    ),
    ToolSpec(
        name="build_document_checklist",
        agent=AgentName.PLANNING,
        description="Turn the official required documents and procedure into evidence-linked tasks.",
        input_model=ChecklistInput,
        output_model=ChecklistOutput,
        uses_llm=False,
    ),
    ToolSpec(
        name="write_plan_summary",
        agent=AgentName.PLANNING,
        description="Gemini rewrites the plan summary and adds up to 5 labelled suggestions; validated by code, template fallback.",
        input_model=ChecklistInput,
        output_model=LlmPlanText,
        uses_llm=True,
    ),
)

TOOLS_BY_NAME: dict[str, ToolSpec] = {t.name: t for t in TOOLS}


def tools_for(agent: AgentName) -> tuple[ToolSpec, ...]:
    return tuple(t for t in TOOLS if t.agent == agent)
