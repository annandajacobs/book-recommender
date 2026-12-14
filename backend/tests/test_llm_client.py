from types import SimpleNamespace

import pytest
from google.genai import errors

from api.core.config import settings
from api.infrastructure.llm import client as llm_client
from api.infrastructure.llm.client import (
    GeminiClient,
    LlmError,
    OllamaClient,
    create_llm_client,
)
from api.infrastructure.llm.schemas import DiscoveryResult


class FakeModels:
    def __init__(self, resposta=None, erro=None):
        self.resposta = resposta
        self.erro = erro
        self.chamadas = []

    def generate_content(self, *, model, contents, config):
        self.chamadas.append({"model": model, "contents": contents, "config": config})
        if self.erro:
            raise self.erro
        return self.resposta


def _resposta(texto, entrada=10, saida=5, pensamento=None):
    return SimpleNamespace(
        text=texto,
        candidates=[SimpleNamespace(finish_reason="STOP")],
        usage_metadata=SimpleNamespace(
            prompt_token_count=entrada,
            candidates_token_count=saida,
            thoughts_token_count=pensamento,
        ),
    )


@pytest.fixture
def fake_sdk(monkeypatch):
    def instalar(**kwargs):
        models = FakeModels(**kwargs)
        monkeypatch.setattr(
            llm_client, "_gemini_sdk_client", lambda api_key: SimpleNamespace(models=models)
        )
        return models

    return instalar


def test_gemini_envia_prompts_e_schema_e_retorna_texto(fake_sdk):
    models = fake_sdk(resposta=_resposta('{"candidatos": []}'))
    llm = GeminiClient(modelo="gemini-teste", api_key="chave")

    texto = llm.chat_json("sistema", "usuario", schema=DiscoveryResult)

    assert texto == '{"candidatos": []}'
    chamada = models.chamadas[0]
    assert chamada["model"] == "gemini-teste"
    assert chamada["contents"] == "usuario"
    assert chamada["config"].system_instruction == "sistema"
    assert chamada["config"].response_mime_type == "application/json"
    assert chamada["config"].response_schema is DiscoveryResult


def test_gemini_acumula_tokens_incluindo_raciocinio(fake_sdk):
    fake_sdk(resposta=_resposta("{}", entrada=100, saida=20, pensamento=30))
    llm = GeminiClient(api_key="chave")

    llm.chat_json("s", "u")
    llm.chat_json("s", "u")

    assert (llm.uso.entrada, llm.uso.saida, llm.uso.chamadas) == (200, 100, 2)


def test_gemini_converte_erro_da_api_em_llm_error(fake_sdk):
    fake_sdk(erro=errors.ServerError(503, {"error": {"message": "overloaded"}}))
    with pytest.raises(LlmError):
        GeminiClient(api_key="chave").chat_json("s", "u")


def test_gemini_resposta_vazia_vira_llm_error(fake_sdk):
    fake_sdk(resposta=_resposta(None))
    with pytest.raises(LlmError, match="vazia"):
        GeminiClient(api_key="chave").chat_json("s", "u")


def test_gemini_sem_chave_vira_llm_error(monkeypatch):
    monkeypatch.setattr(settings, "gemini_api_key", None)
    with pytest.raises(LlmError, match="GEMINI_API_KEY"):
        GeminiClient().chat_json("s", "u")


@pytest.mark.parametrize(
    ("provedor", "classe"), [("gemini", GeminiClient), ("ollama", OllamaClient)]
)
def test_create_llm_client_respeita_provedor(monkeypatch, provedor, classe):
    monkeypatch.setattr(settings, "llm_provider", provedor)
    assert isinstance(create_llm_client(), classe)
