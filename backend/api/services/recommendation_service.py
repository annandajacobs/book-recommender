import logging
from dataclasses import dataclass
from difflib import SequenceMatcher

import httpx
from sqlalchemy.orm import Session, contains_eager

from api.core.config import settings
from api.domain.scoring import score_candidate
from api.filters.candidate_filter import filter_candidates
from api.infrastructure.google_books.book_validator import (
    MatchStatus,
    ValidatedBook,
    validate_book_match,
)
from api.infrastructure.google_books.client import GoogleBooksClient
from api.infrastructure.google_books.query_builder import build_query_from_goal
from api.infrastructure.google_books.schemas import BookCandidate
from api.infrastructure.llm.client import LlmClient, LlmError, create_llm_client
from api.infrastructure.llm.discovery_prompt import build_discovery_prompt
from api.infrastructure.llm.keyword_prompt import build_keyword_extraction_prompt
from api.infrastructure.llm.keyword_validator import (
    KeywordExtractionError,
    validate_keyword_output,
)
from api.infrastructure.llm.output_validator import (
    DiscoveryOutputError,
    LlmOutputError,
    validate_batch_evaluation_output,
    validate_discovery_output,
    validate_single_candidate_output,
)
from api.infrastructure.llm.prompts import (
    build_batch_evaluation_prompt,
    build_single_candidate_prompt,
)
from api.infrastructure.llm.schemas import (
    AvaliacaoCandidato,
    AvaliacaoLoteResult,
    DiscoveryResult,
    GeneroFavorito,
    KeywordExtractionResult,
    PerfilLeitor,
    RankingCandidate,
    SingleCandidateResult,
)
from api.models.reading_history import FeedbackLeitura, ReadingHistory
from api.models.recommendation import (
    FeedbackRecomendacao,
    RecommendationRun,
    RecommendedItem,
)
from api.models.user import User
from api.models.user_goal import UserGoal
from api.models.user_preference import UserPreference
from api.schemas.recommendation import RecommendationOut, RecommendedBook

logger = logging.getLogger(__name__)


CANDIDATOS_PARA_LLM = 8

CANDIDATOS_DA_API = 40

RECOMENDACOES_FINAIS = 3

MAX_GENEROS_NO_PERFIL = 8

MAX_LIVROS_POR_LISTA_NO_PERFIL = 10

MAX_JA_RECOMENDADOS_NO_PERFIL = 20

MAX_RECOMENDACOES_ANTERIORES = 200


@dataclass
class ContextoLeitor:
    """Tudo o que se sabe do leitor para uma rodada de recomendação."""

    preferencias: list[UserPreference]
    reading_history: list[ReadingHistory]
    excluidos: list[RecommendedItem]
    """Recomendações anteriores que não devem voltar nesta rodada."""
    perfil: PerfilLeitor


def item_para_saida(item: RecommendedItem) -> RecommendedBook:
    """Converte um item salvo no formato da API."""
    return RecommendedBook(
        id=item.book_id,
        titulo=item.titulo,
        autor=item.autor,
        thumbnail=item.thumbnail,
        categorias=item.categorias,
        average_rating=item.average_rating,
        ratings_count=item.ratings_count,
        posicao=item.posicao,
        score_deterministico=item.score_deterministico,
        justificativa=item.justificativa,
        status_validacao=item.status_validacao,
        recomendacao_id=item.id,
        feedback=item.feedback,
    )


def run_para_saida(run: RecommendationRun) -> RecommendationOut:
    """Converte uma rodada salva no formato da API."""
    return RecommendationOut(
        id=run.id,
        goal_id=run.goal_id,
        objetivo=run.objetivo,
        pipeline=run.pipeline,
        fallback_usado=run.fallback_usado,
        created_at=run.created_at,
        recomendacoes=[item_para_saida(item) for item in run.itens],
    )


def _valor_nivel(goal: UserGoal) -> str | None:
    """nivel_conhecimento como texto ('iniciante'...), aceitando enum ou str."""
    nivel = goal.nivel_conhecimento
    return getattr(nivel, "value", nivel)


class NoBooksFoundError(Exception):
    """Nenhum candidato sobrou depois dos filtros, em nenhum dos pipelines."""


class CandidatosRejeitadosError(Exception):
    """O LLM avaliou os candidatos e concluiu que nenhum atende ao objetivo.

    Diferente de LlmError/LlmOutputError (LLM indisponível ou resposta
    inválida): aqui houve um julgamento, então NÃO se deve cair no
    fallback por score -- isso recomendaria livros que o LLM acabou de
    reprovar.
    """


class RecommendationService:
    def __init__(
        self,
        db: Session,
        llm: LlmClient | None = None,
        google_books: GoogleBooksClient | None = None,
    ):
        self.db = db
        self.google_books = google_books or GoogleBooksClient()
        self.llm = llm or create_llm_client()

    def recommend(
        self,
        user: User,
        goal: UserGoal,
    ) -> RecommendationOut:
        """Gera recomendações para o objetivo e salva a rodada no banco."""
        contexto = self._carregar_contexto(user, goal)
        resultado = self._gerar(user, goal, contexto)
        return self._salvar(user, goal, resultado)

    def _carregar_contexto(self, user: User, goal: UserGoal) -> ContextoLeitor:
        preferencias = (
            self.db.query(UserPreference)
            .filter(UserPreference.user_id == user.id)
            .all()
        )

        reading_history = (
            self.db.query(ReadingHistory)
            .filter(ReadingHistory.user_id == user.id)
            .order_by(ReadingHistory.started_at.desc())
            .all()
        )

        recomendados_antes = (
            self.db.query(RecommendedItem)
            .join(RecommendedItem.run)
            .options(contains_eager(RecommendedItem.run))
            .filter(RecommendedItem.user_id == user.id)
            .order_by(RecommendedItem.id.desc())
            .limit(MAX_RECOMENDACOES_ANTERIORES)
            .all()
        )

        # Não voltam: o que já foi recomendado para ESTE objetivo (o usuário
        # quer novidades ao buscar de novo) e, em qualquer objetivo, o que
        # foi recusado ou marcado como "já li".
        excluidos = [
            item
            for item in recomendados_antes
            if item.run.goal_id == goal.id
            or item.feedback in (FeedbackRecomendacao.NAO_INTERESSA, FeedbackRecomendacao.JA_LI)
        ]

        return ContextoLeitor(
            preferencias=preferencias,
            reading_history=reading_history,
            excluidos=excluidos,
            perfil=self._montar_perfil(
                user, goal, preferencias, reading_history, recomendados_antes, excluidos
            ),
        )

    def _gerar(
        self,
        user: User,
        goal: UserGoal,
        contexto: ContextoLeitor,
    ) -> RecommendationOut:
        preferencias = contexto.preferencias

        try:
            candidatos_validados = self._descobrir_e_validar(goal.objetivo, contexto.perfil)
        except (DiscoveryOutputError, LlmError, httpx.HTTPError) as exc:
            logger.warning(
                "Etapa de descoberta falhou. Caindo para pipeline legado: %s",
                exc,
            )
            return self._recommend_legado(user=user, goal=goal, contexto=contexto)

        candidatos_novos = filter_candidates(
            [validado.book for validado in candidatos_validados],
            contexto.reading_history,
            contexto.excluidos,
        )

        status_por_id = {
            validado.book.id: validado.status for validado in candidatos_validados
        }

        logger.info(
            "%d candidatos validados restaram após o filtro de histórico e já recomendados.",
            len(candidatos_novos),
        )

        if not candidatos_novos:
            logger.warning(
                "Nenhum candidato validado sobrou (tudo já lido, ou nada "
                "confirmado no Google Books). Caindo para pipeline legado."
            )
            return self._recommend_legado(user=user, goal=goal, contexto=contexto)

        pontuados = [
            (candidate, *score_candidate(candidate, user.idioma_preferido, preferencias))
            for candidate in candidatos_novos
        ]
        pontuados.sort(key=lambda item: item[1], reverse=True)

        top_candidatos = pontuados[:CANDIDATOS_PARA_LLM]

        candidatos_por_id: dict[str, BookCandidate] = {
            candidate.id: candidate for candidate, _, _ in top_candidatos
        }

        ranking_candidates = [
            RankingCandidate(
                id=candidate.id,
                titulo=candidate.titulo,
                autor=candidate.autor,
                idioma=candidate.idioma,
                paginas=candidate.paginas,
                categorias=candidate.categorias,
                descricao=candidate.descricao,
                score_deterministico=score,
                motivo_score=motivo,
                status_validacao=status_por_id.get(candidate.id, MatchStatus.VALIDADO).value,
            )
            for candidate, score, motivo in top_candidatos
        ]

        try:
            resultado_final = self._recomendar_via_llm(
                goal=goal,
                idioma_resposta=user.idioma_preferido or "pt",
                ranking_candidates=ranking_candidates,
                candidatos_por_id=candidatos_por_id,
            )
            fallback_usado = False
        except CandidatosRejeitadosError as exc:
            logger.info("%s Tentando candidatos do pipeline legado.", exc)
            return self._recommend_legado(user=user, goal=goal, contexto=contexto)
        except (LlmOutputError, LlmError) as exc:
            logger.warning(
                "Reranking falhou. Usando fallback por score: %s",
                exc,
            )
            resultado_final = self._fallback_por_score(top_candidatos)
            fallback_usado = True

        return RecommendationOut(
            objetivo=goal.objetivo,
            recomendacoes=resultado_final,
            fallback_usado=fallback_usado,
            pipeline="descoberta",
        )


    @staticmethod
    def _montar_perfil(
        user: User,
        goal: UserGoal,
        preferencias: list[UserPreference],
        reading_history: list[ReadingHistory],
        recomendados_antes: list[RecommendedItem] = (),
        excluidos: list[RecommendedItem] = (),
    ) -> PerfilLeitor:
        """
        Resume o que sabemos do leitor para a descoberta. Histórico e
        recomendações chegam do mais recente para o mais antigo; cada lista
        é limitada para o prompt não crescer sem controle.
        """

        def rotulo(livro: ReadingHistory | RecommendedItem) -> str:
            return f"{livro.titulo} — {livro.autor}" if livro.autor else livro.titulo

        def rotulos(livros, limite: int = MAX_LIVROS_POR_LISTA_NO_PERFIL) -> list[str]:
            # Sem repetir: o mesmo livro pode ter sido recomendado mais de uma vez.
            return list(dict.fromkeys(rotulo(livro) for livro in livros))[:limite]

        def com_feedback(feedback: FeedbackRecomendacao) -> list[RecommendedItem]:
            return [item for item in recomendados_antes if item.feedback == feedback]

        gostou = [e for e in reading_history if e.feedback == FeedbackLeitura.GOSTOU]
        nao_gostou = [e for e in reading_history if e.feedback == FeedbackLeitura.NAO_GOSTOU]
        demais = [
            e
            for e in reading_history
            if e.feedback not in (FeedbackLeitura.GOSTOU, FeedbackLeitura.NAO_GOSTOU)
        ]

        generos = sorted(preferencias, key=lambda p: p.peso, reverse=True)

        return PerfilLeitor(
            nivel_conhecimento=_valor_nivel(goal),
            idioma_preferido=user.idioma_preferido,
            generos_favoritos=[
                GeneroFavorito(genero=p.genero, peso=p.peso)
                for p in generos[:MAX_GENEROS_NO_PERFIL]
            ],
            livros_que_gostou=rotulos(gostou),
            livros_que_nao_gostou=rotulos(nao_gostou),
            livros_ja_lidos=rotulos([*demais, *com_feedback(FeedbackRecomendacao.JA_LI)]),
            sugestoes_que_interessaram=rotulos(com_feedback(FeedbackRecomendacao.INTERESSA)),
            sugestoes_recusadas=rotulos(com_feedback(FeedbackRecomendacao.NAO_INTERESSA)),
            livros_ja_recomendados=rotulos(
                [item for item in excluidos if item.feedback is None],
                MAX_JA_RECOMENDADOS_NO_PERFIL,
            ),
        )

    def _salvar(
        self,
        user: User,
        goal: UserGoal,
        resultado: RecommendationOut,
    ) -> RecommendationOut:
        run = RecommendationRun(
            user_id=user.id,
            goal_id=goal.id,
            objetivo=resultado.objetivo,
            pipeline=resultado.pipeline,
            fallback_usado=resultado.fallback_usado,
            itens=[
                RecommendedItem(
                    user_id=user.id,
                    book_id=livro.id,
                    titulo=livro.titulo,
                    autor=livro.autor,
                    thumbnail=livro.thumbnail,
                    categorias=livro.categorias,
                    average_rating=livro.average_rating,
                    ratings_count=livro.ratings_count,
                    posicao=livro.posicao,
                    score_deterministico=livro.score_deterministico,
                    justificativa=livro.justificativa,
                    status_validacao=livro.status_validacao,
                )
                for livro in resultado.recomendacoes
            ],
        )
        self.db.add(run)
        self.db.commit()
        self.db.refresh(run)
        return run_para_saida(run)

    def _descobrir_e_validar(
        self,
        objetivo: str,
        perfil: PerfilLeitor | None = None,
    ) -> list[ValidatedBook]:
        """
        1. Pede ao LLM uma lista de candidatos (título + autor),
           sem nenhum dado externo -- é uma etapa de RECALL.
        2. Confirma cada candidato no Google Books (em paralelo).
        3. Descarta o que não bateu; mantém 'validado' e 'incerto'.

        Levanta DiscoveryOutputError/LlmError se a chamada ao
        LLM falhar -- quem chama decide cair no pipeline legado.
        """
        system_prompt, user_prompt = build_discovery_prompt(objetivo, perfil)

        raw_output = self.llm.chat_json(system_prompt, user_prompt, schema=DiscoveryResult)

        descoberta: DiscoveryResult = validate_discovery_output(raw_output)

        logger.info(
            "LLM sugeriu %d candidatos na etapa de descoberta.",
            len(descoberta.candidatos),
        )

        pares = self.google_books.validar_candidatos_descoberta(descoberta.candidatos)

        validados = []
        for candidato, resultados_google in pares:
            validado = validate_book_match(candidato, resultados_google)

            if validado is None:
                logger.info(
                    "Candidato descartado (não confirmado no Google Books): %s — %s",
                    candidato.titulo,
                    candidato.autor,
                )
                continue

            validados.append(validado)

        logger.info(
            "%d de %d candidatos confirmados no Google Books.",
            len(validados),
            len(descoberta.candidatos),
        )

        vistos: set[str] = set()
        unicos = []
        for validado in validados:
            if validado.book.id in vistos:
                continue
            vistos.add(validado.book.id)
            unicos.append(validado)

        return unicos


    def _recomendar_via_llm(
        self,
        goal: UserGoal,
        idioma_resposta: str,
        ranking_candidates: list[RankingCandidate],
        candidatos_por_id: dict[str, BookCandidate],
    ) -> list[RecommendedBook]:
        """
        Pede ao LLM uma decisão booleana (atende_objetivo) por candidato e
        aceita, na ordem do score, os que atendem -- até RECOMENDACOES_FINAIS.

        Dois modos (LLM_AVALIACAO_EM_LOTE):
        - em lote (padrão): uma única chamada avalia todos os candidatos;
          rápido e barato com modelos como o Gemini. Candidato sem
          decisão na resposta conta como "não atende".
        - individual: uma chamada por candidato, parando ao completar a
          lista -- modelos locais pequenos (ex.: llama3.2:3b) seguem essa
          divisão com muito mais consistência. Falha em um candidato
          conta como "não atende".

        Se nenhum candidato for aceito:
        - CandidatosRejeitadosError quando o LLM julgou todos e rejeitou;
        - LlmOutputError quando houve falha de avaliação (resposta inválida,
          ou alguma chamada individual falhou) -- não dá para afirmar que
          foi uma rejeição. LlmError da chamada em lote é propagado.
        """

        em_lote = settings.llm_avaliacao_em_lote

        if em_lote:
            decisoes = self._avaliar_em_lote(goal, idioma_resposta, ranking_candidates)
            avaliacoes = ((c, decisoes.get(c.id)) for c in ranking_candidates)
        else:
            # Gerador: cada candidato só é avaliado se ainda faltar vaga.
            avaliacoes = (
                (c, self._avaliar_um(goal, idioma_resposta, c)) for c in ranking_candidates
            )

        scores_por_id = {
            candidate.id: candidate.score_deterministico for candidate in ranking_candidates
        }
        status_por_id = {
            candidate.id: candidate.status_validacao for candidate in ranking_candidates
        }

        aceitos: list[tuple[RankingCandidate, str]] = []
        # No modo individual, decisão None = a chamada falhou para aquele candidato.
        houve_falha_de_avaliacao = False

        for candidate, decisao in avaliacoes:
            if decisao is None:
                houve_falha_de_avaliacao = houve_falha_de_avaliacao or not em_lote
                continue

            if not decisao.atende_objetivo:
                continue

            if any(
                self._titulos_parecidos(candidate.titulo, aceito.titulo)
                for aceito, _ in aceitos
            ):
                logger.info(
                    "Candidato '%s' descartado por ser edição/tradução de obra já aceita.",
                    candidate.titulo,
                )
                continue

            aceitos.append((candidate, decisao.justificativa))

            # Para logo após completar: no modo individual, seguir o loop
            # dispararia mais uma chamada ao LLM à toa.
            if len(aceitos) >= RECOMENDACOES_FINAIS:
                break

        if not aceitos:
            if houve_falha_de_avaliacao:
                raise LlmOutputError(
                    "Nenhum candidato aprovado e houve falhas na avaliação individual."
                )
            raise CandidatosRejeitadosError(
                f"O LLM avaliou {len(ranking_candidates)} candidatos e rejeitou todos."
            )

        logger.info(
            "%d candidatos com atende_objetivo=True: %s",
            len(aceitos),
            [f"{c.titulo} — {c.autor}" for c, _ in aceitos],
        )

        return [
            RecommendedBook(
                id=candidate.id,
                titulo=candidate.titulo,
                autor=candidate.autor,
                thumbnail=candidatos_por_id[candidate.id].thumbnail,
                categorias=candidatos_por_id[candidate.id].categorias,
                average_rating=candidatos_por_id[candidate.id].average_rating,
                ratings_count=candidatos_por_id[candidate.id].ratings_count,
                posicao=posicao,
                score_deterministico=scores_por_id[candidate.id],
                justificativa=justificativa,
                status_validacao=status_por_id.get(candidate.id, "validado"),
            )
            for posicao, (candidate, justificativa) in enumerate(aceitos, start=1)
        ]

    def _avaliar_em_lote(
        self,
        goal: UserGoal,
        idioma_resposta: str,
        ranking_candidates: list[RankingCandidate],
    ) -> dict[str, AvaliacaoCandidato]:
        system_prompt, user_prompt = build_batch_evaluation_prompt(
            objetivo_usuario=goal.objetivo,
            idioma_resposta=idioma_resposta,
            candidatos=ranking_candidates,
            nivel_conhecimento=_valor_nivel(goal),
        )
        raw_output = self.llm.chat_json(
            system_prompt, user_prompt, schema=AvaliacaoLoteResult
        )
        return validate_batch_evaluation_output(raw_output, ranking_candidates)

    def _avaliar_um(
        self,
        goal: UserGoal,
        idioma_resposta: str,
        candidate: RankingCandidate,
    ) -> SingleCandidateResult | None:
        system_prompt, user_prompt = build_single_candidate_prompt(
            objetivo_usuario=goal.objetivo,
            idioma_resposta=idioma_resposta,
            candidato=candidate,
            nivel_conhecimento=_valor_nivel(goal),
        )
        try:
            raw_output = self.llm.chat_json(
                system_prompt, user_prompt, schema=SingleCandidateResult
            )
            return validate_single_candidate_output(raw_output)
        except (LlmOutputError, LlmError) as exc:
            logger.warning(
                "Avaliação individual falhou para '%s': %s. Tratando como não atende.",
                candidate.titulo,
                exc,
            )
            return None

    @staticmethod
    def _titulos_parecidos(a: str, b: str) -> bool:
        """
        Compara dois títulos de forma tolerante, para evitar recomendar a
        mesma obra duas vezes (ex.: edições/traduções diferentes que o
        LLM aceitou em chamadas separadas, sem saber uma da outra).
        """
        ratio = SequenceMatcher(None, a.strip().lower(), b.strip().lower()).ratio()
        return ratio >= 0.82


    @staticmethod
    def _fallback_por_score(
        top_candidatos: list[tuple[BookCandidate, float, str]],
    ) -> list[RecommendedBook]:

        melhores = top_candidatos[:RECOMENDACOES_FINAIS]

        return [
            RecommendedBook(
                id=candidate.id,
                titulo=candidate.titulo,
                autor=candidate.autor,
                thumbnail=candidate.thumbnail,
                categorias=candidate.categorias,
                average_rating=candidate.average_rating,
                ratings_count=candidate.ratings_count,
                posicao=posicao,
                score_deterministico=score,
                justificativa=(
                    "Selecionado automaticamente por score de "
                    f"compatibilidade com seu perfil ({motivo})."
                ),
            )
            for posicao, (candidate, score, motivo) in enumerate(melhores, start=1)
        ]


    def _recommend_legado(
        self,
        user: User,
        goal: UserGoal,
        contexto: ContextoLeitor,
    ) -> RecommendationOut:
        preferencias = contexto.preferencias

        termos_busca = self._extrair_termos_busca(goal.objetivo)

        logger.info("[legado] Termos utilizados na busca: %s", termos_busca)

        query = build_query_from_goal(
            objetivo=termos_busca,
            idioma_preferido=user.idioma_preferido,
            max_results=CANDIDATOS_DA_API,
        )

        candidatos_brutos = self.google_books.search(query)

        logger.info("[legado] Google Books retornou %d candidatos.", len(candidatos_brutos))

        candidatos_filtrados = filter_candidates(
            candidatos_brutos, contexto.reading_history, contexto.excluidos
        )

        logger.info(
            "[legado] %d candidatos permaneceram após o filtro.",
            len(candidatos_filtrados),
        )

        if not candidatos_filtrados:
            raise NoBooksFoundError(
                "Nenhum livro novo encontrado para este objetivo "
                "(todos já foram lidos ou a busca não retornou resultados)."
            )

        pontuados = [
            (candidate, *score_candidate(candidate, user.idioma_preferido, preferencias))
            for candidate in candidatos_filtrados
        ]
        pontuados.sort(key=lambda item: item[1], reverse=True)

        top_candidatos = pontuados[:CANDIDATOS_PARA_LLM]

        candidatos_por_id: dict[str, BookCandidate] = {
            candidate.id: candidate for candidate, _, _ in top_candidatos
        }

        ranking_candidates = [
            RankingCandidate(
                id=candidate.id,
                titulo=candidate.titulo,
                autor=candidate.autor,
                idioma=candidate.idioma,
                paginas=candidate.paginas,
                categorias=candidate.categorias,
                descricao=candidate.descricao,
                score_deterministico=score,
                motivo_score=motivo,
            )
            for candidate, score, motivo in top_candidatos
        ]

        try:
            resultado_final = self._recomendar_via_llm(
                goal=goal,
                idioma_resposta=user.idioma_preferido or "pt",
                ranking_candidates=ranking_candidates,
                candidatos_por_id=candidatos_por_id,
            )
            fallback_usado = False
        except CandidatosRejeitadosError as exc:
            logger.info("[legado] %s Nenhuma recomendação será feita.", exc)
            resultado_final = []
            fallback_usado = False
        except (LlmOutputError, LlmError) as exc:
            logger.warning("[legado] LLM falhou. Usando fallback determinístico: %s", exc)
            resultado_final = self._fallback_por_score(top_candidatos)
            fallback_usado = True

        return RecommendationOut(
            objetivo=goal.objetivo,
            recomendacoes=resultado_final,
            fallback_usado=fallback_usado,
            pipeline="legado",
        )

    def _extrair_termos_busca(self, objetivo: str) -> str:
        try:
            system_prompt, user_prompt = build_keyword_extraction_prompt(objetivo)

            raw_output = self.llm.chat_json(
                system_prompt, user_prompt, schema=KeywordExtractionResult
            )

            resultado = validate_keyword_output(raw_output)

            termos = " ".join(
                keyword.strip() for keyword in resultado.keywords if keyword.strip()
            )

            if not termos:
                logger.warning(
                    "[legado] LLM não retornou palavras-chave. Usando objetivo original."
                )
                return objetivo

            logger.info("[legado] Palavras-chave extraídas: %s", termos)

            return termos

        except (KeywordExtractionError, LlmError) as exc:
            logger.warning("[legado] Extração de palavras-chave falhou: %s", exc)
            return objetivo