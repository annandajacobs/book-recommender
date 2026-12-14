import json

import pytest

from api.core.config import settings
from api.domain.scoring import genero_combina, score_candidate
from api.infrastructure.google_books.book_validator import validate_book_match
from api.infrastructure.google_books.schemas import BookCandidate
from api.infrastructure.llm.discovery_prompt import build_discovery_prompt
from api.infrastructure.llm.output_validator import validate_discovery_output
from api.infrastructure.llm.schemas import (
    DiscoveryCandidate,
    GeneroFavorito,
    PerfilLeitor,
)
from api.models.reading_history import FeedbackLeitura, ReadingHistory
from api.models.recommendation import RecommendedItem
from api.models.user import User
from api.models.user_goal import NivelConhecimento, UserGoal
from api.models.user_preference import UserPreference
from api.services.recommendation_service import (
    MAX_LIVROS_POR_LISTA_NO_PERFIL,
    RecommendationService,
)
from tests.test_batch_evaluation import FakeDb as FakeDbBase
from tests.test_batch_evaluation import FakeGoogleBooks, FakeQuery

# ---------- comparação de gênero (scoring) ----------


@pytest.mark.parametrize(
    ("genero", "categoria"),
    [
        ("ficção científica", "Fiction / Science Fiction / General"),
        ("Fantasia", "Fiction / Fantasy / Epic"),
        ("terror", "Fiction / Horror"),
        ("biografia", "Biography & Autobiography / Science & Technology"),
        ("autoajuda", "Self-Help / Personal Growth"),
        ("poesia", "Poesia brasileira"),  # categoria já em português
        ("Fantasy", "Fiction / Fantasy"),  # gênero já em inglês
    ],
)
def test_genero_combina_com_categoria_em_ingles_ou_portugues(genero, categoria):
    assert genero_combina(genero, [categoria])


@pytest.mark.parametrize(
    ("genero", "categoria"),
    [
        ("arte", "Business / Smart Investing"),  # só palavra inteira
        ("ficção científica", "Fiction"),  # gosto específico não pontua ficção genérica
        ("romance", "Fiction / Horror"),
    ],
)
def test_genero_nao_combina(genero, categoria):
    assert not genero_combina(genero, [categoria])


def test_score_aplica_peso_do_genero_em_portugues():
    livro = BookCandidate(id="1", titulo="Duna", categorias=["Fiction / Science Fiction"])
    preferencias = [UserPreference(genero="ficção científica", peso=0.5)]

    score, motivo = score_candidate(livro, None, preferencias)

    assert score == 3.0  # base 1.0 + 4.0 * 0.5
    assert "ficção científica" in motivo


def test_score_usa_generos_inferidos_quando_google_so_diz_fiction():
    livro = BookCandidate(
        id="1", titulo="O Hobbit", categorias=["Fiction"], generos_inferidos=["fantasia"]
    )

    score, _ = score_candidate(livro, None, [UserPreference(genero="fantasia", peso=0.9)])

    assert score == 4.6  # base 1.0 + 4.0 * 0.9


def test_score_sem_generos_inferidos_mantem_comportamento_anterior():
    livro = BookCandidate(id="1", titulo="O Hobbit", categorias=["Fiction"])
    score, _ = score_candidate(livro, None, [UserPreference(genero="fantasia", peso=0.9)])
    assert score == 1.0


# ---------- gêneros vindos da descoberta ----------


def test_descoberta_normaliza_generos():
    raw = json.dumps(
        {
            "candidatos": [
                {
                    "titulo": "Duna",
                    "autor": "Frank Herbert",
                    "generos": ["Ficção  Científica", "ficção científica", "", "Aventura", "Épico", "x"],
                },
                {"titulo": "Sem gêneros", "autor": "Autor"},
            ]
        }
    )

    duna, sem_generos = validate_discovery_output(raw).candidatos

    assert duna.generos == ["ficção científica", "aventura", "épico"]
    assert sem_generos.generos == []


def test_validacao_leva_generos_para_o_livro_sem_alterar_categorias():
    candidato = DiscoveryCandidate(titulo="O Hobbit", autor="Tolkien", generos=["fantasia"])
    google = [BookCandidate(id="g1", titulo="O Hobbit", autor="J.R.R. Tolkien", categorias=["Fiction"])]

    validado = validate_book_match(candidato, google)

    assert validado.book.generos_inferidos == ["fantasia"]
    assert validado.book.categorias == ["Fiction"]
    assert google[0].generos_inferidos == []  # não altera o objeto original


# ---------- prompt de descoberta ----------


def _payload(user_prompt: str) -> dict:
    return json.loads(user_prompt)


def test_descoberta_sem_perfil_nao_envia_o_campo():
    _, user_prompt = build_discovery_prompt("aprender python")
    assert "perfil_leitor" not in _payload(user_prompt)


def test_descoberta_envia_so_os_campos_preenchidos_do_perfil():
    perfil = PerfilLeitor(
        nivel_conhecimento="iniciante",
        generos_favoritos=[GeneroFavorito(genero="fantasia", peso=0.9)],
        livros_que_gostou=["O Hobbit — J.R.R. Tolkien"],
    )

    _, user_prompt = build_discovery_prompt("um livro de aventura", perfil)

    assert _payload(user_prompt)["perfil_leitor"] == {
        "nivel_conhecimento": "iniciante",
        "generos_favoritos": [{"genero": "fantasia", "peso": 0.9}],
        "livros_que_gostou": ["O Hobbit — J.R.R. Tolkien"],
    }


def test_descoberta_com_perfil_vazio_nao_envia_o_campo():
    _, user_prompt = build_discovery_prompt("x", PerfilLeitor())
    assert "perfil_leitor" not in _payload(user_prompt)


# ---------- montagem do perfil ----------


def _entrada(titulo, feedback=None, autor="Autor"):
    return ReadingHistory(book_id=titulo, titulo=titulo, autor=autor, feedback=feedback)


def test_perfil_separa_historico_por_feedback_e_ordena_generos():
    historico = [
        _entrada("Gostei", FeedbackLeitura.GOSTOU),
        _entrada("Não gostei", FeedbackLeitura.NAO_GOSTOU),
        _entrada("Neutro", FeedbackLeitura.NEUTRO),
        _entrada("Sem feedback", autor=None),
    ]
    preferencias = [
        UserPreference(genero="poesia", peso=0.3),
        UserPreference(genero="fantasia", peso=0.9),
    ]
    goal = UserGoal(objetivo="x", nivel_conhecimento=NivelConhecimento.AVANCADO)

    perfil = RecommendationService._montar_perfil(
        User(idioma_preferido="pt"), goal, preferencias, historico
    )

    assert perfil.nivel_conhecimento == "avancado"
    assert perfil.idioma_preferido == "pt"
    assert [g.genero for g in perfil.generos_favoritos] == ["fantasia", "poesia"]
    assert perfil.livros_que_gostou == ["Gostei — Autor"]
    assert perfil.livros_que_nao_gostou == ["Não gostei — Autor"]
    assert perfil.livros_ja_lidos == ["Neutro — Autor", "Sem feedback"]


def test_perfil_limita_o_tamanho_das_listas():
    historico = [
        _entrada(f"Livro {i}", FeedbackLeitura.GOSTOU)
        for i in range(MAX_LIVROS_POR_LISTA_NO_PERFIL + 5)
    ]

    perfil = RecommendationService._montar_perfil(User(), UserGoal(objetivo="x"), [], historico)

    # Mantém os primeiros (o histórico chega do mais recente para o mais antigo).
    assert len(perfil.livros_que_gostou) == MAX_LIVROS_POR_LISTA_NO_PERFIL
    assert perfil.livros_que_gostou[0] == "Livro 0 — Autor"


# ---------- integração no serviço ----------


class FakeDb(FakeDbBase):
    def __init__(self, preferencias, historico):
        self.por_modelo = {
            UserPreference: preferencias,
            ReadingHistory: historico,
            RecommendedItem: [],
        }

    def query(self, model):
        return FakeQuery(self.por_modelo[model])


class GravadorLlm:
    """Grava os prompts recebidos e devolve respostas pré-definidas."""

    def __init__(self, respostas):
        self.respostas = list(respostas)
        self.prompts = []

    def chat_json(self, system_prompt, user_prompt, schema=None):
        self.prompts.append(json.loads(user_prompt))
        return self.respostas.pop(0)


def test_servico_envia_perfil_na_descoberta_e_nivel_na_avaliacao(monkeypatch):
    monkeypatch.setattr(settings, "llm_avaliacao_em_lote", True)
    db = FakeDb(
        preferencias=[UserPreference(genero="ficção científica", peso=0.8)],
        historico=[_entrada("Duna", FeedbackLeitura.GOSTOU, autor="Frank Herbert")],
    )
    llm = GravadorLlm(
        [
            json.dumps(
                {
                    "candidatos": [
                        {"titulo": "Fundação", "autor": "Autor", "generos": ["ficção científica"]}
                    ]
                }
            ),
            json.dumps(
                {"avaliacoes": [{"id": "d1", "atende_objetivo": True, "justificativa": "j"}]}
            ),
        ]
    )
    servico = RecommendationService(db=db, llm=llm, google_books=FakeGoogleBooks())
    goal = UserGoal(objetivo="space opera", nivel_conhecimento=NivelConhecimento.INICIANTE)

    out = servico.recommend(User(id=1, idioma_preferido="pt"), goal)

    descoberta, avaliacao = llm.prompts
    assert descoberta["perfil_leitor"] == {
        "nivel_conhecimento": "iniciante",
        "idioma_preferido": "pt",
        "generos_favoritos": [{"genero": "ficção científica", "peso": 0.8}],
        "livros_que_gostou": ["Duna — Frank Herbert"],
    }
    assert avaliacao["nivel_conhecimento"] == "iniciante"
    assert [b.titulo for b in out.recomendacoes] == ["Fundação"]
    # Gênero vindo da descoberta pontua (1.0 base + 4.0 * 0.8) mesmo sem
    # categorias do Google, mas não é enviado à avaliação como evidência.
    assert out.recomendacoes[0].score_deterministico == 4.2
    assert "generos_inferidos" not in avaliacao["candidatos"][0]
    assert "generos" not in avaliacao["candidatos"][0]
