"""Education Context Layer: reviewed, version-controlled education meaning (D-043). See education-context/README.md."""

from app.context.loader import CONTEXT_ROOT, ContextError, EducationContext, get_context, load_context
from app.context.models import normalize_term

__all__ = ["CONTEXT_ROOT", "ContextError", "EducationContext", "get_context", "load_context", "normalize_term"]
