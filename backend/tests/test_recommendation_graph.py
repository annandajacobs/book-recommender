"""Caminhos do grafo de recomendação e o endpoint de streaming."""

import json

import pytest

from api.core.config import settings
from api.infrastructure.llm.client import LlmError
from api.models.user import User
from api.models.user_goal import UserGoal
from api.services.recommendation_service import NoBooksFoundError, RecommendationService
from tests.fakes_api import criar_objetivo as _criar_objetivo
from tests.fakes_api import login as _login
from tests.test_batch_evaluation import (
    DESCOBERTA,
    KEYWORDS,
    LIVROS_BUSCA,
    LIVROS_DESCOBERTA,
    FakeDb,
    FakeGoogleBooks,
    FakeLlm,
    _lote,
    _rejeita,
)


@pytest.fixture(autouse=True)
def modo_lote(monkeypatch):
    monkeypatch.setattr(settings, "llm_avaliacao_em_lote", True)


def _executar(respostas, google=None):
    """Roda o grafo em modo streaming e devolve (etapas, resultado)."""
    servico = RecommendationService(
        db=FakeDb(), llm=FakeLlm(respostas), google_books=google or FakeGoogleBooks()
    )
    etapas, resultado = [], None
    for tipo, dados in servico.recommend_stream(
        User(id=1, idioma_preferido="pt"), UserGoal(objetivo="x")
    ):
        if tipo == "progresso":
            etapas.append(dados["etapa"])
        else:
            resultado = dados
    return etapas, resultado


def test_caminho_feliz():
    etapas, out = _executar([DESCOBERTA, _lote(("d0", True), ("d1", True))])

    assert etapas == ["descobrir", "validar", "pontuar", "avaliar"]
    assert out.pipeline == "descoberta" and out.fallback_usado is False
    assert [b.id for b in out.recomendacoes] == ["d0", "d1"]


def test_descoberta_falha_vai_direto_para_o_legado():
    etapas, out = _executar([LlmError("503"), KEYWORDS, _lote(("k0", True))])

    assert etapas == ["descobrir", "buscar_legado", "pontuar", "avaliar"]
    assert out.pipeline == "legado"
    assert [b.id for b in out.recomendacoes] == ["k0"]


def test_nada_confirmado_no_google_vai_para_o_legado():
    class GoogleSemMatch(FakeGoogleBooks):
        def validar_candidatos_descoberta(self, candidatos):
            return [(c, []) for c in candidatos]

    etapas, out = _executar([DESCOBERTA, KEYWORDS, _lote(("k1", True))], GoogleSemMatch())

    assert etapas == ["descobrir", "validar", "buscar_legado", "pontuar", "avaliar"]
    assert out.pipeline == "legado"


def test_rejeicao_na_descoberta_tenta_legado_e_rejeicao_no_legado_termina_vazio():
    etapas, out = _executar(
        [DESCOBERTA, _rejeita(LIVROS_DESCOBERTA), KEYWORDS, _rejeita(LIVROS_BUSCA)]
    )

    assert etapas == [
        "descobrir", "validar", "pontuar", "avaliar",
        "buscar_legado", "pontuar", "avaliar",
    ]  # fmt: skip
    assert out.recomendacoes == [] and out.fallback_usado is False


def test_avaliacao_indisponivel_usa_fallback_por_score():
    etapas, out = _executar([DESCOBERTA, LlmError("cota")])

    assert etapas == ["descobrir", "validar", "pontuar", "avaliar", "fallback_score"]
    assert out.fallback_usado is True and len(out.recomendacoes) == 3


def test_legado_sem_livros_levanta_no_books_found():
    class GoogleVazio(FakeGoogleBooks):
        def search(self, query):
            return []

    with pytest.raises(NoBooksFoundError):
        _executar([LlmError("503"), KEYWORDS], GoogleVazio())


def test_recommend_sem_stream_percorre_o_mesmo_grafo():
    servico = RecommendationService(
        db=FakeDb(),
        llm=FakeLlm([DESCOBERTA, _lote(("d2", True))]),
        google_books=FakeGoogleBooks(),
    )
    out = servico.recommend(User(id=1, idioma_preferido="pt"), UserGoal(objetivo="x"))
    assert [b.id for b in out.recomendacoes] == ["d2"]


# ---------- endpoint SSE (com banco) ----------


def _eventos_sse(texto: str) -> list[tuple[str, dict]]:
    eventos = []
    for bloco in texto.strip().split("\n\n"):
        linhas = dict(linha.split(": ", 1) for linha in bloco.splitlines())
        eventos.append((linhas["event"], json.loads(linhas["data"])))
    return eventos


def test_endpoint_stream_envia_progresso_e_resultado_salvo(client, llm):
    headers = _login(client, "stream@teste.com")
    _criar_objetivo(client, headers)

    r = client.post("/api/v1/recommendations/stream", json={}, headers=headers)

    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/event-stream")
    eventos = _eventos_sse(r.text)
    assert [dados["etapa"] for tipo, dados in eventos if tipo == "progresso"] == [
        "descobrir", "validar", "pontuar", "avaliar",
    ]  # fmt: skip
    tipo, resultado = eventos[-1]
    assert tipo == "resultado"
    assert resultado["id"] is not None
    assert [b["titulo"] for b in resultado["recomendacoes"]] == ["Duna", "Fundação", "Neuromancer"]

    historico = client.get("/api/v1/recommendations/historico", headers=headers).json()
    assert historico[0]["id"] == resultado["id"]


def test_endpoint_stream_sem_livros_novos_envia_evento_de_erro(client, llm):
    headers = _login(client, "stream-erro@teste.com")
    _criar_objetivo(client, headers)
    for _ in range(2):  # esgota os 6 livros do roteiro
        client.post("/api/v1/recommendations/", json={}, headers=headers)

    r = client.post("/api/v1/recommendations/stream", json={}, headers=headers)

    tipo, dados = _eventos_sse(r.text)[-1]
    assert tipo == "erro" and dados["status"] == 404


def test_endpoint_stream_sem_objetivo_responde_400_antes_do_stream(client, llm):
    headers = _login(client, "sem-goal@teste.com")
    r = client.post("/api/v1/recommendations/stream", json={}, headers=headers)
    assert r.status_code == 400
