from typing import Any

from pydantic import BaseModel


class RankingCandidate(BaseModel):
    """
    Um candidato já filtrado + com score determinístico, pronto pro LLM avaliar
    """

    id: str
    titulo: str
    autor: str | None = None
    idioma: str | None = None
    paginas: int | None = None
    categorias: list[str] = []
    descricao: str | None = None
    score_deterministico: float
    motivo_score: str
    status_validacao: str = "validado"
    """'validado' (título+autor batem com o Google Books) ou 'incerto'
    (achamos um registro parecido, mas a confiança do match é baixa).
    Vem do book_validator; o LLM usa isso para calibrar a justificativa."""


class AvaliacaoCandidato(BaseModel):
    """Decisão do LLM sobre um candidato, na avaliação em lote."""

    id: str
    atende_objetivo: bool
    justificativa: str


class AvaliacaoLoteResult(BaseModel):
    """Avaliação de todos os candidatos numa única chamada ao LLM."""

    avaliacoes: list[AvaliacaoCandidato]


class KeywordExtractionResult(BaseModel):
    """Resultado da extração de palavras-chave de um objetivo descritivo.

    Mantido apenas para o pipeline legado (fallback caso a descoberta
    semântica falhe).
    """

    keywords: list[str]


class DiscoveryCandidate(BaseModel):
    """
    Um palpite de livro feito pelo LLM na etapa de descoberta.

    Não é confiável ainda -- título e autor podem ser alucinados.
    Precisa passar pela validação no Google Books antes de virar
    um RankingCandidate.
    """

    titulo: str
    autor: str | None = None
    generos: list[str] = []
    """Gêneros segundo o LLM (não confirmados). Servem só como sinal de
    afinidade no score -- nunca como evidência na avaliação."""


class GeneroFavorito(BaseModel):
    genero: str
    peso: float


class PerfilLeitor(BaseModel):
    """Contexto do leitor enviado à descoberta para personalizar as sugestões.

    O objetivo continua tendo prioridade; o perfil só refina a escolha.
    """

    nivel_conhecimento: str | None = None
    idioma_preferido: str | None = None
    generos_favoritos: list[GeneroFavorito] = []
    livros_que_gostou: list[str] = []
    livros_que_nao_gostou: list[str] = []
    livros_ja_lidos: list[str] = []
    """Demais livros do histórico (sem feedback): só para não repetir."""
    sugestoes_que_interessaram: list[str] = []
    """Recomendações anteriores que o leitor marcou como interessantes."""
    sugestoes_recusadas: list[str] = []
    """Recomendações anteriores que o leitor marcou como "não é pra mim"."""
    livros_ja_recomendados: list[str] = []
    """Já recomendados para este objetivo, sem feedback: só para não repetir."""


class DiscoveryResult(BaseModel):
    """Resposta completa e já validada (schema) da etapa de descoberta."""

    candidatos: list[DiscoveryCandidate]


class SingleCandidateResult(BaseModel):
    """Resposta do LLM para avaliação de UM único candidato por vez."""

    atende_objetivo: bool
    justificativa: str


class GoalIntentResult(BaseModel):
    """Intenção extraída no modo 'objetivo' (já normalizada pelo validador)."""

    objetivo: str
    nivel_conhecimento: str | None = None
    """'iniciante' | 'intermediario' | 'avancado' | None (sem indício claro)."""


class ConversaIntentResult(BaseModel):
    """
    Mensagem enviada numa conversa que já tem um objetivo: o LLM decide se
    é um AJUSTE desse objetivo ou um pedido NOVO.
    """

    tipo: str
    """'ajuste' | 'novo_objetivo'."""
    ajuste: str | None = None
    """tipo == 'ajuste': a instrução, autossuficiente e com referências resolvidas."""
    objetivo: str | None = None
    """tipo == 'novo_objetivo': o novo objetivo, como em GoalIntentResult."""
    nivel_conhecimento: str | None = None


class GenreItemRaw(BaseModel):
    """Item de gênero como o LLM devolveu -- pode vir sujo (peso como texto etc.)."""

    genero: str
    peso: Any = None


class GenreIntentRaw(BaseModel):
    """Saída crua do LLM no modo 'gênero'. Aceita também lista de strings."""

    generos: list[GenreItemRaw | str]


class GenreItem(BaseModel):
    genero: str
    peso: float


class GenreIntentResult(BaseModel):
    """Intenção extraída no modo 'gênero' (já normalizada pelo validador)."""

    generos: list[GenreItem]