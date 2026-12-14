import json

import pytest

from api.infrastructure.llm.client import LlmError
from api.infrastructure.llm.intent_validator import (
    IntentOutputError,
    validate_genre_intent_output,
    validate_goal_intent_output,
)
from api.schemas.intent import IntentModo
from api.services.intent_service import IntentService


class FakeLlm:
    def __init__(self, resposta: str | None = None, erro: Exception | None = None):
        self.resposta = resposta
        self.erro = erro

    def chat_json(self, system_prompt: str, user_prompt: str, schema=None) -> str:
        self.schema = schema
        if self.erro:
            raise self.erro
        return self.resposta


# ---------- validadores ----------


def test_objetivo_normaliza_nivel_com_acento_e_caixa():
    raw = json.dumps({"objetivo": "  aprender   python ", "nivel_conhecimento": "Intermediário"})
    result = validate_goal_intent_output(raw)
    assert result.objetivo == "aprender python"
    assert result.nivel_conhecimento == "intermediario"


@pytest.mark.parametrize("nivel", [None, "", "null", "sei lá"])
def test_objetivo_nivel_invalido_vira_none(nivel):
    raw = json.dumps({"objetivo": "ficção científica", "nivel_conhecimento": nivel})
    assert validate_goal_intent_output(raw).nivel_conhecimento is None


def test_objetivo_vazio_levanta_erro():
    with pytest.raises(IntentOutputError):
        validate_goal_intent_output(json.dumps({"objetivo": "   "}))


def test_objetivo_e_truncado_no_limite_da_coluna():
    raw = json.dumps({"objetivo": "a" * 400})
    assert len(validate_goal_intent_output(raw).objetivo) == 255


def test_generos_dedup_clamp_e_limite():
    raw = json.dumps(
        {
            "generos": [
                {"genero": "Fantasia", "peso": 1.7},
                {"genero": "fantasia", "peso": 0.2},  # duplicado
                {"genero": "terror", "peso": "alto"},  # peso inválido -> padrão
                "romance",  # string pura é aceita
                {"genero": "poesia", "peso": -3},
                {"genero": "biografia"},
                {"genero": "história"},  # 6º -> cortado
            ]
        }
    )
    generos = validate_genre_intent_output(raw).generos
    assert [(g.genero, g.peso) for g in generos] == [
        ("fantasia", 1.0),
        ("terror", 0.6),
        ("romance", 0.6),
        ("poesia", 0.0),
        ("biografia", 0.6),
    ]


def test_generos_vazio_levanta_erro():
    with pytest.raises(IntentOutputError):
        validate_genre_intent_output(json.dumps({"generos": []}))


def test_json_invalido_levanta_erro():
    with pytest.raises(IntentOutputError):
        validate_genre_intent_output("isto não é json")


# ---------- serviço ----------


def test_servico_objetivo_com_llm():
    llm = FakeLlm(json.dumps({"objetivo": "aprender Python", "nivel_conhecimento": "iniciante"}))
    out = IntentService(llm).interpretar("quero aprender python, nunca programei", IntentModo.OBJETIVO)
    assert out.interpretado_por_llm is True
    assert out.objetivo == "aprender Python"
    assert out.nivel_conhecimento.value == "iniciante"


def test_servico_objetivo_fallback_quando_llm_cai():
    llm = FakeLlm(erro=LlmError("LLM fora do ar"))
    out = IntentService(llm).interpretar("romance de época", IntentModo.OBJETIVO)
    assert out.interpretado_por_llm is False
    assert out.objetivo == "romance de época"
    assert out.nivel_conhecimento is None


def test_servico_genero_com_llm():
    llm = FakeLlm(json.dumps({"generos": [{"genero": "fantasia", "peso": 0.9}]}))
    out = IntentService(llm).interpretar("amo fantasia", IntentModo.GENERO)
    assert out.interpretado_por_llm is True
    assert [(g.genero, g.peso) for g in out.generos] == [("fantasia", 0.9)]


def test_servico_genero_fallback_quebra_o_texto():
    llm = FakeLlm("lixo")
    out = IntentService(llm).interpretar("Fantasia, terror e poesia", IntentModo.GENERO)
    assert out.interpretado_por_llm is False
    assert [g.genero for g in out.generos] == ["fantasia", "terror", "poesia"]