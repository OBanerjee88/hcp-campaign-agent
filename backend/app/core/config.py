"""
Application configuration — all settings loaded from environment variables.
Settings are validated at startup — missing required values fail fast.
"""
from functools import lru_cache
from typing import Literal

from pydantic import AnyHttpUrl, EmailStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ── App ──────────────────────────────────────────────────────────────────
    APP_NAME: str = "HCP Campaign Agent"
    APP_ENV: Literal["development", "uat", "production"] = "development"
    APP_SECRET_KEY: str
    DEBUG: bool = False
    LOG_LEVEL: str = "INFO"
    CORS_ORIGINS: list[str] = ["http://localhost:3000", "http://localhost:80"]

    # ── Database ──────────────────────────────────────────────────────────────
    DATABASE_URL: str
    DATABASE_POOL_SIZE: int = 20
    DATABASE_MAX_OVERFLOW: int = 40

    # ── Redis ─────────────────────────────────────────────────────────────────
    REDIS_URL: str
    REDIS_AGENT_STATE_DB: int = 1

    # ── Object Storage ────────────────────────────────────────────────────────
    STORAGE_BACKEND: Literal["minio", "s3"] = "minio"
    MINIO_ENDPOINT: str = "localhost:9000"
    MINIO_ROOT_USER: str = ""
    MINIO_ROOT_PASSWORD: str = ""
    MINIO_BUCKET_ASSETS: str = "hcp-assets"
    MINIO_BUCKET_EXPORTS: str = "hcp-exports"
    MINIO_BUCKET_CONSENT_FORMS: str = "hcp-consent-forms"
    MINIO_USE_SSL: bool = False
    AWS_ACCESS_KEY_ID: str = ""
    AWS_SECRET_ACCESS_KEY: str = ""
    AWS_REGION: str = "us-east-1"
    S3_BUCKET_ASSETS: str = ""

    # ── ChromaDB ──────────────────────────────────────────────────────────────
    CHROMADB_HOST: str = "localhost"
    CHROMADB_PORT: int = 8001
    CHROMADB_AUTH_TOKEN: str = ""
    CHROMA_COLLECTION_CLAIMS: str = "approved_claims"
    CHROMA_COLLECTION_REGULATORY: str = "regulatory_rules"
    CHROMA_COLLECTION_BRAND_VOICE: str = "brand_voice"

    # ── LLM ──────────────────────────────────────────────────────────────────
    ANTHROPIC_API_KEY: str = ""
    ANTHROPIC_MODEL: str = "claude-sonnet-4-5"
    ANTHROPIC_MAX_TOKENS: int = 8192
    OPENAI_API_KEY: str = ""
    OPENAI_MODEL: str = "gpt-4o"
    OLLAMA_BASE_URL: str = "http://localhost:11434"
    OLLAMA_MODEL: str = "llama3.1"

    # Per-agent LLM routing
    LLM_RESEARCH_AGENT: Literal["anthropic", "openai", "ollama"] = "anthropic"
    LLM_SEGMENTATION_AGENT: Literal["anthropic", "openai", "ollama"] = "anthropic"
    LLM_CONTENT_AGENT: Literal["anthropic", "openai", "ollama"] = "anthropic"
    LLM_COMPLIANCE_AGENT: Literal["anthropic", "openai", "ollama"] = "anthropic"
    LLM_DEPLOY_AGENT: Literal["anthropic", "openai", "ollama"] = "anthropic"
    LLM_ANALYTICS_AGENT: Literal["anthropic", "openai", "ollama"] = "anthropic"

    # ── Email ─────────────────────────────────────────────────────────────────
    SMTP_HOST: str = "localhost"
    SMTP_PORT: int = 1025
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_FROM_EMAIL: str = "noreply@hcpcampaignagent.com"
    SMTP_FROM_NAME: str = "HCP Campaign Agent"
    SMTP_USE_TLS: bool = False
    SENDGRID_API_KEY: str = ""
    MAILGUN_API_KEY: str = ""
    MAILGUN_DOMAIN: str = ""

    # ── Auth ─────────────────────────────────────────────────────────────────
    JWT_SECRET_KEY: str
    JWT_ALGORITHM: str = "HS256"
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
    JWT_REFRESH_TOKEN_EXPIRE_DAYS: int = 30

    # ── Stripe ────────────────────────────────────────────────────────────────
    STRIPE_SECRET_KEY: str = ""
    STRIPE_WEBHOOK_SECRET: str = ""
    STRIPE_PRICE_STARTER_MONTHLY: str = ""
    STRIPE_PRICE_GROWTH_MONTHLY: str = ""
    STRIPE_PRICE_SCALE_MONTHLY: str = ""

    # ── Monitoring ────────────────────────────────────────────────────────────
    SENTRY_DSN: str = ""
    SENTRY_TRACES_SAMPLE_RATE: float = 0.1
    METRICS_ENABLED: bool = True

    # ── Feature Flags ─────────────────────────────────────────────────────────
    FEATURE_PROGRAMMATIC_ADS: bool = False
    FEATURE_CLM_PACKAGER: bool = False
    FEATURE_MULTI_LLM_ROUTING: bool = False
    FEATURE_SELF_HOSTED_EMAIL: bool = True
    FEATURE_DEMO_MODE: bool = False

    # ── External APIs ─────────────────────────────────────────────────────────
    NPI_REGISTRY_BASE_URL: str = "https://npiregistry.cms.hhs.gov/api"
    NCBI_API_KEY: str = ""
    PUBMED_BASE_URL: str = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
    CLINICAL_TRIALS_BASE_URL: str = "https://clinicaltrials.gov/api/v2"

    @field_validator("CORS_ORIGINS", mode="before")
    @classmethod
    def parse_cors(cls, v):
        if isinstance(v, str):
            return [i.strip() for i in v.split(",")]
        return v

    @property
    def is_production(self) -> bool:
        return self.APP_ENV == "production"

    @property
    def is_development(self) -> bool:
        return self.APP_ENV == "development"

    @property
    def celery_broker_url(self) -> str:
        return self.REDIS_URL

    @property
    def celery_result_backend(self) -> str:
        return self.REDIS_URL


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]


settings = get_settings()
