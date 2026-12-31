from pydantic import Field
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """
    Application Settings
    Loads configuration from environment variables
    """

    # Database
    DATABASE_URL: str

    # OpenAI
    OPENAI_API_KEY: str
    # OpenAI stops serving gpt-4o-mini, used until now, on 14 January 2027 and
    # names gpt-6-luna as its replacement. Changing only this line is not enough:
    # the gpt-6 family rejects max_tokens, see generator_service._request.
    OPENAI_MODEL: str = "gpt-6-luna"
    # The default of gpt-6-luna is "medium", whose thinking counts against the
    # output limit and rules out a temperature. Empty leaves the parameter out,
    # for models that do not reason.
    OPENAI_REASONING_EFFORT: str | None = "none"
    # Answers arrive as JSON, which needs more room than the visible text.
    OPENAI_MAX_TOKENS: int = Field(default=500, ge=100, le=1000)
    # For both attempts together; the frontend proxy gives up after 30 s.
    OPENAI_TIMEOUT_SECONDS: float = Field(default=20, gt=0, le=25)
    CHAT_MAX_CONCURRENT: int = Field(default=2, ge=1, le=8)

    # Embedding Model
    BGE_MODEL_PATH: str = "./app/ml_models/bge-m3"
    BGE_MODEL_NAME: str = "BAAI/bge-m3"
    # Threads for torch's intra-op pool. 0 reads the container's CPU quota from
    # the cgroup, which is the right default: torch otherwise sizes the pool
    # from the host's cores and oversubscribes a fraction of a core. Set this by
    # hand only where the cgroup reports no quota.
    TORCH_NUM_THREADS: int = Field(default=0, ge=0, le=64)

    # Rate Limiting (centralized configuration)
    # Natural Mode (LLM-powered chatbot)
    # Raised with the mini-model swap: an answer costs a fraction of a cent, and
    # 20 per day per IP cut off real visitors on a public portfolio.
    RATE_LIMIT_NATURAL_DAILY: int = 50  # Max requests per day per IP
    RATE_LIMIT_NATURAL_MONTHLY: int = 400  # Max requests per month per IP
    # All visitors together. Caps the bill, however many addresses somebody has.
    RATE_LIMIT_NATURAL_TOTAL_DAILY: int = 500

    # Listen Mode (search-only, no LLM)
    RATE_LIMIT_LISTEN_DAILY: int = 40  # Max requests per day per IP
    RATE_LIMIT_LISTEN_MONTHLY: int = 200  # Max requests per month per IP

    # The same value as in Vercel. With it the Next.js proxy proves that a question is
    # passed on by it, and the limits count for each visitor. Empty: for all together.
    CHAT_PROXY_SECRET: str = ""

    # CORS
    CORS_ORIGINS: str = "http://localhost:3000"

    # Verification
    SKIP_VERIFICATION: bool = False
    # Measured on 2026-12-31 with sentences whose author did not know the rules,
    # about 100 true and 100 plausible but false ones per language, each against
    # the one row it cites:
    #   German  0.55 accepts 86 % of the true and 15 % of the false ones,
    #           0.60 accepts 80 % and 9 %
    #   English 0.55 accepts 90 % and 18 %, 0.60 accepts 87 % and 11 %
    # The rules in claim_rules stop most of the false ones. Beyond them a higher
    # threshold mostly costs true sentences: what still passes swaps two roles or
    # says the opposite, in the words of the row. The lower bound keeps the check
    # meaningful if this is ever tuned by hand (scripts/calibrate_verifier.py).
    VERIFICATION_THRESHOLD: float = Field(default=0.55, ge=0.4, le=1.0)
    VERIFICATION_THRESHOLD_EN: float = Field(default=0.60, ge=0.4, le=1.0)

    # Provisional English settings: retain the German values until measured.
    EXCERPT_FLOOR_EN: float = Field(default=0.40, ge=0.0, le=1.0)
    EXCERPT_GAP_EN: float = Field(default=0.03, ge=0.0, le=1.0)

    # Application
    ENVIRONMENT: str = "development"
    DEBUG: bool = True
    LOG_LEVEL: str = "INFO"

    # Server
    HOST: str = "0.0.0.0"
    PORT: int = 8000

    @property
    def cors_origins_list(self) -> list[str]:
        """Parse CORS origins string to list"""
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",")]

    class Config:
        env_file = ".env"
        case_sensitive = True


# Global settings instance
settings = Settings()
