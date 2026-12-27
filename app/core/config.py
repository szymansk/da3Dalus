from pathlib import Path
from typing import Annotated

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

# Canonical, absolute project paths — the single source of truth.
#
# These MUST be absolute and CWD-independent: airfoil .dat files are written
# by the OpenVSP importer and read back by analysis/UI from (potentially)
# different working directories. A CWD-relative airfoils dir made
# procedurally-generated airfoils (e.g. Spitfire's naca14012 / naca4-923-a0.6)
# land outside the read directory, so they appeared "missing" after import.
REPO_ROOT: Path = Path(__file__).resolve().parents[2]
AIRFOILS_DIR: Path = REPO_ROOT / "components" / "airfoils"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    PROJECT_NAME: str = "My FastAPI Project"
    VERSION: str = "1.0.0"
    UVICORN_HOST: str = "127.0.0.1"

    # Construction plan artifacts directory.  Always resolved to an absolute
    # path so that a relative env-var override becomes absolute regardless of
    # the working directory at startup.
    ARTIFACTS_BASE_DIR: Path = Path("/tmp/da3dalus_artifacts")

    # Materialised airfoil files (gh-1583): a cache of the airfoil table for readers that need
    # a file path. Content-hash keyed, so an entry never goes stale; safe to delete at any time.
    AIRFOIL_CACHE_DIR: Path = REPO_ROOT / "tmp" / "airfoil_cache"

    @field_validator("ARTIFACTS_BASE_DIR", mode="after")
    @classmethod
    def _resolve_artifacts_dir(cls, v: Path) -> Path:
        return v.resolve()

    # ------------------------------------------------------------------
    # AI Copilot (gh-902 / gh-916)
    # ------------------------------------------------------------------
    # API key for the LiteLLM hub (OpenAI-compatible).  SecretStr so it
    # is masked in repr/logs; access the raw value with .get_secret_value().
    # NoDecode on the two optional strings (gh-1520): on Python 3.14 the
    # multimethod 1.x that cadquery pins makes issubclass(typing.Union,
    # Sequence) true once cadquery is imported, so pydantic-settings would
    # JSON-decode every `X | None` env value. Drop it once cadquery allows
    # multimethod >= 2.1.
    COPILOT_API_KEY: Annotated[SecretStr | None, NoDecode] = None
    # Base URL of the LiteLLM hub.  None → use the OpenAI default endpoint.
    COPILOT_BASE_URL: Annotated[str | None, NoDecode] = None
    # Chat model routed through the hub.
    COPILOT_MODEL: str = "claude-sonnet-4-6"
    # Embedding model (used from Slice 4 / RAG onward).
    COPILOT_EMBEDDING_MODEL: str = "text-embedding-3-large"


settings = Settings()
