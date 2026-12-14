"""
Clientes de LLM.

O resto do sistema depende só do protocolo `LlmClient` (`chat_json`) e da
exceção `LlmError` -- nunca de um SDK específico. Assim dá para trocar de
provedor (Gemini <-> Ollama) por configuração e usar fakes nos testes.
"""

import logging
from dataclasses import dataclass
from functools import lru_cache
from typing import Protocol

import httpx
from pydantic import BaseModel

from api.core.config import settings

logger = logging.getLogger(__name__)


class LlmError(Exception):
    """Falha ao chamar o LLM (rede, autenticação, cota, resposta vazia...).

    Quem chama trata como "LLM indisponível" e cai no fallback adequado.
    Erros de CONTEÚDO (JSON fora do schema etc.) continuam sendo
    responsabilidade dos validadores.
    """


@dataclass
class UsoTokens:
    """Tokens acumulados por uma instância de cliente (base para medir custo)."""

    entrada: int = 0
    saida: int = 0
    chamadas: int = 0

    def registrar(self, entrada: int | None, saida: int | None) -> None:
        self.entrada += entrada or 0
        self.saida += saida or 0
        self.chamadas += 1


class LlmClient(Protocol):
    modelo: str
    uso: UsoTokens

    def chat_json(
        self,
        system_prompt: str,
        user_prompt: str,
        schema: type[BaseModel] | None = None,
    ) -> str:
        """Retorna o texto JSON produzido pelo modelo.

        `schema`, quando informado, é usado como saída estruturada pelos
        provedores que suportam isso. O texto ainda passa pelos
        validadores de quem chama.
        """
        ...


class GeminiClient:
    def __init__(self, modelo: str | None = None, api_key: str | None = None):
        self.modelo = modelo or settings.gemini_model
        self.api_key = api_key or settings.gemini_api_key
        self.uso = UsoTokens()

    def chat_json(
        self,
        system_prompt: str,
        user_prompt: str,
        schema: type[BaseModel] | None = None,
    ) -> str:
        from google.genai import errors, types

        if not self.api_key:
            raise LlmError("GEMINI_API_KEY não configurada no .env")

        config = types.GenerateContentConfig(
            system_instruction=system_prompt,
            temperature=settings.llm_temperature,
            response_mime_type="application/json",
            response_schema=schema,
        )

        try:
            response = _gemini_sdk_client(self.api_key).models.generate_content(
                model=self.modelo,
                contents=user_prompt,
                config=config,
            )
        except (errors.APIError, httpx.HTTPError) as exc:
            raise LlmError(f"Falha ao chamar o Gemini ({self.modelo}): {exc}") from exc

        usage = response.usage_metadata
        if usage is not None:
            # Tokens de "raciocínio" (thoughts) são cobrados como saída.
            self.uso.registrar(
                usage.prompt_token_count,
                (usage.candidates_token_count or 0) + (usage.thoughts_token_count or 0),
            )

        texto = response.text
        if not texto:
            motivo = response.candidates[0].finish_reason if response.candidates else None
            raise LlmError(f"Gemini retornou resposta vazia (finish_reason={motivo})")

        return texto


@lru_cache(maxsize=4)
def _gemini_sdk_client(api_key: str):
    """Um cliente do SDK por chave, reaproveitado entre requisições."""
    from google import genai
    from google.genai import types

    return genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(
            timeout=int(settings.llm_timeout_segundos * 1000),
            # Retry com backoff só para erros transitórios (cota/servidor).
            retry_options=types.HttpRetryOptions(
                attempts=3,
                http_status_codes=[429, 500, 502, 503, 504],
            ),
        ),
    )


class OllamaClient:
    """Modelo local via Ollama (útil para desenvolvimento offline)."""

    def __init__(self, modelo: str | None = None, base_url: str | None = None):
        self.modelo = modelo or settings.ollama_model
        self.base_url = base_url or settings.ollama_base_url
        self.uso = UsoTokens()

    def chat_json(
        self,
        system_prompt: str,
        user_prompt: str,
        schema: type[BaseModel] | None = None,
    ) -> str:
        payload = {
            "model": self.modelo,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "format": "json",
            "stream": False,
            "options": {"temperature": settings.llm_temperature},
        }
        try:
            with httpx.Client(timeout=180.0) as client:
                response = client.post(f"{self.base_url}/api/chat", json=payload)
                response.raise_for_status()
            data = response.json()
            texto = data["message"]["content"]
        except (httpx.HTTPError, ValueError, KeyError) as exc:
            raise LlmError(f"Falha ao chamar o Ollama ({self.modelo}): {exc}") from exc

        self.uso.registrar(data.get("prompt_eval_count"), data.get("eval_count"))
        return texto


def create_llm_client() -> LlmClient:
    """Instancia o cliente do provedor configurado em LLM_PROVIDER."""
    if settings.llm_provider == "ollama":
        return OllamaClient()
    return GeminiClient()
