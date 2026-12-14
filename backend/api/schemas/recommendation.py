from datetime import datetime

from pydantic import BaseModel

from api.models.recommendation import FeedbackRecomendacao


class RecommendedBook(BaseModel):
    id: str
    """Id do livro no Google Books."""
    titulo: str
    autor: str | None = None
    thumbnail: str | None = None
    categorias: list[str] = []
    average_rating: float | None = None
    ratings_count: int | None = None
    paginas: int | None = None
    posicao: int
    score_deterministico: float
    justificativa: str
    status_validacao: str = "validado"
    recomendacao_id: int | None = None
    """Id do item salvo (recommended_items): use para enviar feedback."""
    feedback: FeedbackRecomendacao | None = None


class RecommendationOut(BaseModel):
    id: int | None = None
    """Id da rodada salva (recommendation_runs)."""
    goal_id: int | None = None
    objetivo: str
    ajustes: list[str] = []
    """Ajustes da conversa considerados nesta rodada."""
    recomendacoes: list[RecommendedBook]
    fallback_usado: bool = False
    pipeline: str = "descoberta"
    """'descoberta' (LLM descobre -> Google Books valida -> LLM
    avalia) ou 'legado' (busca por keywords, usado quando a
    descoberta semântica falha)."""
    created_at: datetime | None = None


class RecommendationRequest(BaseModel):
    goal_id: int | None = None
    """Se omitido, usa o objetivo ativo mais recente do usuário."""


class FeedbackUpdate(BaseModel):
    feedback: FeedbackRecomendacao | None
    """Obrigatório no corpo; null desfaz o feedback."""
