from functools import lru_cache
from typing import Literal, Self

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ThinkingSetting = Literal["", "minimal", "low", "medium", "high"]


class Settings(BaseSettings):
    """Central configuration. Every value comes from the environment or ai-service/.env (git-ignored)."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    service_api_key: SecretStr = Field(min_length=32, description="Shared secret required from the .NET backend.")
    environment: str = "Development"
    log_level: str = "INFO"
    max_request_bytes: int = Field(default=2_000_000, gt=0)

    # Gemini provider (D-047). "vertex-ai": Application Default Credentials; project, location and model set together or not
    # at all (D-032). "gemini-api": a Gemini Developer API key (GEMINI_API_KEY) plus LLM_MODEL; project/location are ignored.
    llm_provider: Literal["vertex-ai", "gemini-api"] = "vertex-ai"
    gemini_api_key: SecretStr | None = None
    # Most Gemini requests (attempts, retries included) sent per day; 0 = no limit. The day starts at 00:00 UTC-8 (Google's
    # free-tier quota resets at midnight Pacific time). Counted in llm_daily_usage_file so a restart does not reset it.
    llm_daily_request_limit: int = Field(default=0, ge=0, le=100_000)
    llm_daily_usage_file: str = ".runtime/ai-daily-requests.json"
    google_cloud_project: str | None = None
    google_cloud_location: str | None = None
    llm_model: str | None = None
    embedding_model: str | None = None
    # Per-attempt HTTP timeout. With the default 2 retries the worst case (3 x 45 s + backoff) stays inside the 240 s agent timeout.
    llm_timeout_seconds: float = Field(default=45.0, gt=0, le=600)
    llm_max_retries: int = Field(default=2, ge=0, le=10)
    llm_retry_initial_seconds: float = Field(default=4.0, gt=0, le=60)
    # Minimum spacing between Gemini calls; 0 disables pacing.
    llm_min_interval_seconds: float = Field(default=0.0, ge=0, le=60)
    # Comma-separated models tried in order when LLM_MODEL's daily quota is used up. Kept empty on Vertex AI (no daily cap;
    # a silent model switch would make results harder to compare).
    llm_fallback_models: str = ""
    # Optional Gemini uses, switchable to save credit: web search grounding during discovery, and AI wording of plan
    # summaries (the rule-based summary is used instead; facts, checklist and evidence are identical).
    search_enabled: bool = True
    planning_ai_wording: bool = True

    # Thinking level per AI operation (decision D-039), sent as ThinkingConfig.thinking_level; "" = the model's default
    # (MEDIUM for gemini-3.5-flash). thinking_budget is never sent. An unknown value fails at startup.
    llm_thinking_extraction: ThinkingSetting = "medium"  # first deployment (user, 2026-11-26); LOW only if Gate 3c-a shows no recall loss
    llm_thinking_profile: ThinkingSetting = "minimal"
    llm_thinking_planning: ThinkingSetting = "minimal"
    llm_thinking_ocr: ThinkingSetting = "minimal"
    llm_thinking_search: ThinkingSetting = "low"
    # Prices per million tokens used for cost ESTIMATES (Standard PayGo, global endpoint). Output includes thinking tokens.
    # Confirmed via search results of the pricing page, 2026-11-26; live-page check pending (docs/CLOUD_USAGE.md).
    llm_price_input_per_million: float = Field(default=1.50, gt=0)
    llm_price_output_per_million: float = Field(default=9.00, gt=0)
    # Hard cap per run on estimated AI spend; a call whose worst case could cross it is not sent.
    llm_max_run_cost_usd: float = Field(default=0.75, gt=0, le=5)

    @field_validator("llm_thinking_extraction", "llm_thinking_profile", "llm_thinking_planning", "llm_thinking_ocr",
                     "llm_thinking_search", mode="before")
    @classmethod
    def _normalise_thinking(cls, value: object) -> object:
        return value.strip().lower() if isinstance(value, str) else value

    @model_validator(mode="after")
    def _vertex_settings_complete_or_absent(self) -> Self:
        if self.llm_provider == "gemini-api":
            if self.gemini_api_key is not None and not (self.llm_model and self.llm_model.strip()):
                raise ValueError("incomplete Gemini API configuration, missing: LLM_MODEL")
            return self
        values = {"GOOGLE_CLOUD_PROJECT": self.google_cloud_project, "GOOGLE_CLOUD_LOCATION": self.google_cloud_location,
                  "LLM_MODEL": self.llm_model}
        missing = [name for name, value in values.items() if not (value and value.strip())]
        if 0 < len(missing) < len(values):
            raise ValueError(f"incomplete Vertex AI configuration, missing: {', '.join(missing)}")
        return self

    @property
    def llm_fallback_model_list(self) -> list[str]:
        return [m.strip() for m in self.llm_fallback_models.split(",") if m.strip()]

    @property
    def llm_config_complete(self) -> bool:
        """Vertex AI: project, location and model are set. Gemini API: key and model are set. Says nothing about whether the
        credentials are valid."""
        if self.llm_provider == "gemini-api":
            return bool(self.gemini_api_key and self.gemini_api_key.get_secret_value().strip() and self.llm_model)
        return bool(self.google_cloud_project and self.google_cloud_location and self.llm_model)


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]  # required fields come from the environment
