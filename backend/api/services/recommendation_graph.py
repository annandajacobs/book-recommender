"""
Orquestração do pipeline de recomendação com LangGraph.

Este módulo define só a TOPOLOGIA: o estado compartilhado, quais etapas
existem e para onde cada uma segue. O trabalho de cada etapa (chamar o
Gemini, o Google Books, pontuar...) fica nos métodos `no_*` do
RecommendationService, que recebe o banco e os clientes por injeção.

    descobrir ─► validar ─► pontuar ─► avaliar ─► FIM
        │           │          ▲          ├─ falhou ──────────► fallback_score ─► FIM
        └───────────┴─► buscar_legado ◄───┴─ rejeitou tudo (só se veio da descoberta;
                                              no legado, termina sem recomendações)

Cada etapa avisa o que está fazendo via `progresso()`. Esses avisos só
aparecem quando o grafo roda com `stream_mode="custom"` (endpoint de
streaming); numa execução normal (`invoke`) são ignorados.
"""

from dataclasses import dataclass, field
from typing import Literal, Protocol, TypedDict

from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

# Importados de verdade (não só para type checking): o LangGraph lê as
# anotações do estado em tempo de execução.
from api.infrastructure.google_books.schemas import BookCandidate
from api.infrastructure.llm.schemas import DiscoveryResult, PerfilLeitor
from api.models.reading_history import ReadingHistory
from api.models.recommendation import RecommendedItem
from api.models.user import User
from api.models.user_goal import UserGoal
from api.models.user_preference import UserPreference
from api.schemas.recommendation import RecommendedBook


@dataclass
class ContextoLeitor:
    """Tudo o que se sabe do leitor para uma rodada de recomendação."""

    preferencias: list[UserPreference]
    reading_history: list[ReadingHistory]
    excluidos: list[RecommendedItem]
    """Recomendações anteriores que não devem voltar nesta rodada."""
    perfil: PerfilLeitor
    ajustes: list[str] = field(default_factory=list)
    """Refinamentos que o leitor fez ao objetivo na conversa, do mais antigo
    para o mais recente."""


Pipeline = Literal["descoberta", "legado"]
DesfechoAvaliacao = Literal["aprovado", "rejeitado", "falhou"]


class EstadoRecomendacao(TypedDict, total=False):
    # Entrada
    user: User
    goal: UserGoal
    contexto: ContextoLeitor

    # Preenchido pelas etapas
    pipeline: Pipeline
    descoberta: DiscoveryResult | None
    """None quando a descoberta falhou ou não trouxe nada utilizável."""
    candidatos: list[BookCandidate]
    status_por_id: dict[str, str]
    """'validado'/'incerto' por id; vazio no pipeline legado."""
    top_candidatos: list[tuple[BookCandidate, float, str]]
    """(livro, score, motivo) dos melhores por score, que vão para a avaliação."""
    desfecho_avaliacao: DesfechoAvaliacao

    # Saída
    recomendacoes: list[RecommendedBook]
    fallback_usado: bool


class Etapas(Protocol):
    """O que o grafo precisa de quem implementa as etapas."""

    def no_descobrir(self, estado: EstadoRecomendacao) -> dict: ...
    def no_validar(self, estado: EstadoRecomendacao) -> dict: ...
    def no_buscar_legado(self, estado: EstadoRecomendacao) -> dict: ...
    def no_pontuar(self, estado: EstadoRecomendacao) -> dict: ...
    def no_avaliar(self, estado: EstadoRecomendacao) -> dict: ...
    def no_fallback_score(self, estado: EstadoRecomendacao) -> dict: ...


def progresso(etapa: str, mensagem: str) -> None:
    """Emite um aviso de progresso para quem estiver ouvindo o stream."""
    try:
        escrever = get_stream_writer()
    except RuntimeError:
        return  # etapa chamada fora de uma execução do grafo (ex.: testes)
    escrever({"etapa": etapa, "mensagem": mensagem})


# ---------- roteamento ----------


def _depois_de_descobrir(estado: EstadoRecomendacao) -> str:
    return "validar" if estado.get("descoberta") else "buscar_legado"


def _depois_de_validar(estado: EstadoRecomendacao) -> str:
    return "pontuar" if estado.get("candidatos") else "buscar_legado"


def _depois_de_avaliar(estado: EstadoRecomendacao) -> str:
    desfecho = estado["desfecho_avaliacao"]
    if desfecho == "aprovado":
        return END
    if desfecho == "falhou":
        return "fallback_score"
    # Rejeitou tudo: a descoberta ainda tem a chance do legado; o legado não.
    return "buscar_legado" if estado.get("pipeline") == "descoberta" else END


def construir_grafo(etapas: Etapas) -> CompiledStateGraph:
    grafo = StateGraph(EstadoRecomendacao)

    grafo.add_node("descobrir", etapas.no_descobrir)
    grafo.add_node("validar", etapas.no_validar)
    grafo.add_node("buscar_legado", etapas.no_buscar_legado)
    grafo.add_node("pontuar", etapas.no_pontuar)
    grafo.add_node("avaliar", etapas.no_avaliar)
    grafo.add_node("fallback_score", etapas.no_fallback_score)

    grafo.add_edge(START, "descobrir")
    grafo.add_conditional_edges("descobrir", _depois_de_descobrir, ["validar", "buscar_legado"])
    grafo.add_conditional_edges("validar", _depois_de_validar, ["pontuar", "buscar_legado"])
    grafo.add_edge("buscar_legado", "pontuar")
    grafo.add_edge("pontuar", "avaliar")
    grafo.add_conditional_edges(
        "avaliar", _depois_de_avaliar, ["fallback_score", "buscar_legado", END]
    )
    grafo.add_edge("fallback_score", END)

    return grafo.compile()
