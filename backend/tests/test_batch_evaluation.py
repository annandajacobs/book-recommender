import json

import pytest

from api.core.config import settings
from api.infrastructure.google_books.schemas import BookCandidate
from api.infrastructure.llm.client import LlmError
from api.infrastructure.llm.output_validator import (
    LlmOutputError,
    validate_batch_evaluation_output,
)
from api.infrastructure.llm.schemas import AvaliacaoLoteResult, RankingCandidate
from api.models.user import User
from api.models.user_goal import UserGoal
from api.services.recommendation_service import (
    CandidatosRejeitadosError,
    RecommendationService,
)


def _candidato(id_: str, titulo: str, score: float = 1.0) -> RankingCandidate:
    return RankingCandidate(
        id=id_, titulo=titulo, autor="Autor", score_deterministico=score, motivo_score="-"
    )


CANDIDATOS = [
    _candidato("a", "Duna", 9.0),
    _candidato("b", "Fundação", 8.0),
    _candidato("c", "Neuromancer", 7.0),
    _candidato("d", "Hyperion", 6.0),
    _candidato("e", "Solaris", 5.0),
]


def _lote(*decisoes: tuple[str, bool]) -> str:
    return json.dumps(
        {
            "avaliacoes": [
                {"id": id_, "atende_objetivo": ok, "justificativa": f"just {id_}"}
                for id_, ok in decisoes
            ]
        }
    )


# ---------- validador ----------


def test_lote_ignora_ids_fora_dos_candidatos():
    decisoes = validate_batch_evaluation_output(_lote(("a", True), ("zzz", True)), CANDIDATOS)
    assert set(decisoes) == {"a"}


def test_lote_id_repetido_vale_a_primeira_decisao():
    decisoes = validate_batch_evaluation_output(_lote(("a", True), ("a", False)), CANDIDATOS)
    assert decisoes["a"].atende_objetivo is True


@pytest.mark.parametrize(
    "raw", ["não é json", json.dumps({"outra": []}), _lote(("zzz", True)), _lote()]
)
def test_lote_invalido_ou_sem_ids_validos_levanta_erro(raw):
    with pytest.raises(LlmOutputError):
        validate_batch_evaluation_output(raw, CANDIDATOS)


# ---------- serviço ----------


class FakeLlm:
    def __init__(self, respostas):
        self.respostas = list(respostas)
        self.schemas = []

    def chat_json(self, system_prompt, user_prompt, schema=None):
        self.schemas.append(schema)
        resposta = self.respostas.pop(0)
        if isinstance(resposta, Exception):
            raise resposta
        return resposta


def _servico(llm) -> RecommendationService:
    return RecommendationService(db=None, llm=llm, google_books=object())


def _recomendar(servico, candidatos=CANDIDATOS):
    por_id = {c.id: BookCandidate(id=c.id, titulo=c.titulo) for c in candidatos}
    return servico._recomendar_via_llm(
        goal=UserGoal(objetivo="ficção científica"),
        idioma_resposta="pt",
        ranking_candidates=candidatos,
        candidatos_por_id=por_id,
    )


@pytest.fixture
def modo_lote(monkeypatch):
    monkeypatch.setattr(settings, "llm_avaliacao_em_lote", True)


@pytest.fixture
def modo_individual(monkeypatch):
    monkeypatch.setattr(settings, "llm_avaliacao_em_lote", False)


def test_lote_faz_uma_chamada_e_mantem_ordem_do_score(modo_lote):
    # LLM responde fora de ordem; o resultado segue o score e para em 3.
    llm = FakeLlm([_lote(("e", True), ("c", True), ("a", True), ("d", True), ("b", False))])

    livros = _recomendar(_servico(llm))

    assert llm.schemas == [AvaliacaoLoteResult]
    assert [b.id for b in livros] == ["a", "c", "d"]
    assert [b.posicao for b in livros] == [1, 2, 3]
    assert livros[0].justificativa == "just a"


def test_lote_candidato_sem_decisao_conta_como_nao_atende(modo_lote):
    llm = FakeLlm([_lote(("b", True))])
    assert [b.id for b in _recomendar(_servico(llm))] == ["b"]


def test_lote_descarta_edicoes_da_mesma_obra(modo_lote):
    candidatos = [_candidato("x", "O Hobbit", 9.0), _candidato("y", "O Hobbit.", 8.0)]
    llm = FakeLlm([_lote(("x", True), ("y", True))])
    assert [b.id for b in _recomendar(_servico(llm), candidatos)] == ["x"]


@pytest.mark.parametrize(
    ("resposta", "erro"), [(LlmError("cota"), LlmError), ("lixo", LlmOutputError)]
)
def test_lote_indisponivel_ou_invalido_propaga_para_fallback(modo_lote, resposta, erro):
    with pytest.raises(erro):
        _recomendar(_servico(FakeLlm([resposta])))


def test_lote_com_todos_rejeitados_nao_e_tratado_como_falha(modo_lote):
    llm = FakeLlm([_lote(*[(c.id, False) for c in CANDIDATOS])])
    with pytest.raises(CandidatosRejeitadosError):
        _recomendar(_servico(llm))


def _individual(ok: bool) -> str:
    return json.dumps({"atende_objetivo": ok, "justificativa": "j"})


def test_individual_para_ao_completar_e_tolera_falha_pontual(modo_individual):
    llm = FakeLlm(
        [
            _individual(True),  # a
            LlmError("timeout"),  # b: falha conta como "não atende"
            _individual(True),  # c
            _individual(True),  # d -> completa 3
            _individual(True),  # e: não deve ser chamado
        ]
    )

    livros = _recomendar(_servico(llm))

    assert [b.id for b in livros] == ["a", "c", "d"]
    assert len(llm.respostas) == 1


def test_individual_todos_rejeitados_sem_falhas(modo_individual):
    llm = FakeLlm([_individual(False)] * len(CANDIDATOS))
    with pytest.raises(CandidatosRejeitadosError):
        _recomendar(_servico(llm))


def test_individual_sem_aprovados_com_alguma_falha_conta_como_falha(modo_individual):
    # Não dá para afirmar que o LLM rejeitou tudo se uma avaliação falhou.
    respostas = [_individual(False)] * (len(CANDIDATOS) - 1) + [LlmError("timeout")]
    with pytest.raises(LlmOutputError):
        _recomendar(_servico(FakeLlm(respostas)))


# ---------- fluxo completo do recommend() ----------


class FakeQuery:
    def __init__(self, resultado=None):
        self.resultado = resultado or []

    def filter(self, *args):
        return self

    def order_by(self, *args):
        return self

    join = options = limit = order_by

    def all(self):
        return self.resultado


class FakeDb:
    """Usuário sem preferências, histórico nem recomendações anteriores."""

    def query(self, model):
        return FakeQuery()

    def add(self, obj):
        pass

    def commit(self):
        pass

    def refresh(self, obj):
        pass


LIVROS_DESCOBERTA = [
    BookCandidate(id=f"d{i}", titulo=titulo, autor="Autor")
    for i, titulo in enumerate(["Duna", "Fundação", "Neuromancer", "Hyperion"])
]
LIVROS_BUSCA = [
    BookCandidate(id=f"k{i}", titulo=titulo, autor="Outro")
    for i, titulo in enumerate(["Solaris", "Ubik", "Kindred", "Akira"])
]


class FakeGoogleBooks:
    def validar_candidatos_descoberta(self, candidatos):
        por_titulo = {b.titulo: b for b in LIVROS_DESCOBERTA}
        return [(c, [por_titulo[c.titulo]]) for c in candidatos]

    def search(self, query):
        return LIVROS_BUSCA


DESCOBERTA = json.dumps(
    {"candidatos": [{"titulo": b.titulo, "autor": b.autor} for b in LIVROS_DESCOBERTA]}
)
KEYWORDS = json.dumps({"keywords": ["ficção científica"]})


def _rejeita(livros) -> str:
    return _lote(*[(b.id, False) for b in livros])


def _recommend(llm):
    servico = RecommendationService(db=FakeDb(), llm=llm, google_books=FakeGoogleBooks())
    return servico.recommend(User(id=1, idioma_preferido="pt"), UserGoal(objetivo="x"))


def test_rejeicao_na_descoberta_tenta_o_pipeline_legado(modo_lote):
    llm = FakeLlm(
        [DESCOBERTA, _rejeita(LIVROS_DESCOBERTA), KEYWORDS, _lote(("k1", True))]
    )

    out = _recommend(llm)

    assert out.pipeline == "legado"
    assert out.fallback_usado is False
    assert [b.id for b in out.recomendacoes] == ["k1"]


def test_rejeicao_nos_dois_pipelines_nao_recomenda_nada(modo_lote):
    llm = FakeLlm(
        [DESCOBERTA, _rejeita(LIVROS_DESCOBERTA), KEYWORDS, _rejeita(LIVROS_BUSCA)]
    )

    out = _recommend(llm)

    assert out.recomendacoes == []
    assert out.fallback_usado is False
    assert out.pipeline == "legado"


def test_llm_indisponivel_na_avaliacao_mantem_fallback_por_score(modo_lote):
    llm = FakeLlm([DESCOBERTA, LlmError("503")])

    out = _recommend(llm)

    assert out.pipeline == "descoberta"
    assert out.fallback_usado is True
    assert len(out.recomendacoes) == 3
