from typing import Literal

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """
    Configurações centrais da aplicação.
    Lê automaticamente do arquivo .env na raiz do backend.
    """

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    postgres_user: str = "postgres"
    postgres_password: str = "postgres"
    postgres_db: str = "books"
    postgres_host: str = "localhost"
    postgres_port: int = 5433

    secret_key: str = "secret"
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 60 * 24

    google_books_api_key: str | None = None
    google_books_base_url: str = "https://www.googleapis.com/books/v1/volumes" 

    # Provedor de LLM: "gemini" (padrão, API do Google) ou "ollama" (modelo local).
    llm_provider: Literal["gemini", "ollama"] = "gemini"
    llm_temperature: float = 0.2
    llm_timeout_segundos: float = 60.0
    # True: avalia todos os candidatos numa única chamada (rápido e barato
    # com modelos maiores). False: uma chamada por candidato, como era
    # necessário com modelos locais pequenos.
    llm_avaliacao_em_lote: bool = True

    gemini_api_key: str | None = None
    gemini_model: str = "gemini-3.5-flash-lite"

    # Aceita os nomes antigos do .env (OLLAMA_URL, LLM_MODEL) por compatibilidade.
    ollama_base_url: str = Field(
        default="http://localhost:11434",
        validation_alias=AliasChoices("ollama_base_url", "ollama_url"),
    )
    ollama_model: str = Field(
        default="llama3.2:3b",
        validation_alias=AliasChoices("ollama_model", "llm_model"),
    )

    @property
    def database_url(self) -> str:
        return (
            f"postgresql+psycopg://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )

settings = Settings()

