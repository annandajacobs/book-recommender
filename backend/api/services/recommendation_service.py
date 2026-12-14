import logging
from collections.abc import Iterator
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
from api.services.recommendation_graph import (
    ContextoLeitor,
    EstadoRecomendacao,
    construir_grafo,
    progresso,
)

logger = logging.getLogger(__name__)


CANDIDATOS_PARA_LLM = 8

CANDIDATOS_DA_API = 40

RECOMENDACOES_FINAIS = 3

MAX_GENEROS_NO_PERFIL = 8

MAX_LIVROS_POR_LISTA_NO_PERFIL = 10

MAX_JA_RECOMENDADOS_NO_PERFIL = 20

MAX_RECOMENDACOES_ANTERIORES = 200

MAX_AJUSTES_NA_RODADA = 10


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
        paginas=item.paginas,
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
        ajustes=run.ajustes or [],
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
        self.grafo = construir_grafo(self)

    def recommend(
        self,
        user: User,
        goal: UserGoal,
    ) -> RecommendationOut:
        """Gera recomendações para o objetivo e salva a rodada no banco."""
        estado = self.grafo.invoke(self._estado_inicial(user, goal))
        return self._salvar(user, goal, self._resultado(estado))

    def recommend_stream(
        self,
        user: User,
        goal: UserGoal,
    ) -> Iterator[tuple[str, dict | RecommendationOut]]:
        """
        Como recommend(), mas vai devolvendo o progresso de cada etapa:
        ("progresso", {"etapa", "mensagem"}) ... e, por fim,
        ("resultado", RecommendationOut) já salvo.
        """
        estado_final: EstadoRecomendacao | None = None

        for modo, dados in self.grafo.stream(
            self._estado_inicial(user, goal), stream_mode=["custom", "values"]
        ):
            if modo == "custom":
                yield "progresso", dados
            else:
                estado_final = dados

        yield "resultado", self._salvar(user, goal, self._resultado(estado_final))

    def _estado_inicial(self, user: User, goal: UserGoal) -> EstadoRecomendacao:
        return {
            "user": user,
            "goal": goal,
            "contexto": self._carregar_contexto(user, goal),
            "pipeline": "descoberta",
            "recomendacoes": [],
            "fallback_usado": False,
        }

    @staticmethod
    def _resultado(estado: EstadoRecomendacao) -> RecommendationOut:
        return RecommendationOut(
            objetivo=estado["goal"].objetivo,
            ajustes=estado["contexto"].ajustes,
            recomendacoes=estado["recomendacoes"],
            fallback_usado=estado["fallback_usado"],
            pipeline=estado["pipeline"],
        )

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

        # Os mais recentes: um ajuste novo pode substituir um antigo.
        ajustes = [refinamento.ajuste for refinamento in goal.ajustes][-MAX_AJUSTES_NA_RODADA:]

        return ContextoLeitor(
            preferencias=preferencias,
            reading_history=reading_history,
            excluidos=excluidos,
            ajustes=ajustes,
            perfil=self._montar_perfil(
                user, goal, preferencias, reading_history, recomendados_antes, excluidos
            ),
        )

    # ---------- nós do grafo (topologia em recommendation_graph.py) ----------

    def no_descobrir(self, estado: EstadoRecomendacao) -> dict:
        progresso("descobrir", "Pensando em livros para o seu pedido…")
        try:
            descoberta = self._descobrir(
                estado["goal"].objetivo, estado["contexto"].perfil, estado["contexto"].ajustes
            )
        except (DiscoveryOutputError, LlmError) as exc:
            logger.warning("Etapa de descoberta falhou. Caindo para pipeline legado: %s", exc)
            return {"descoberta": None}
        return {"descoberta": descoberta}

    def no_validar(self, estado: EstadoRecomendacao) -> dict:
        descoberta = estado["descoberta"]
        progresso(
            "validar", f"Conferindo {len(descoberta.candidatos)} sugestões no Google Books…"
        )
        try:
            validados = self._validar(descoberta)
        except httpx.HTTPError as exc:
            logger.warning("Validação no Google Books falhou. Caindo para pipeline legado: %s", exc)
            return {"candidatos": []}

        contexto = estado["contexto"]
        candidatos = filter_candidates(
            [validado.book for validado in validados],
            contexto.reading_history,
            contexto.excluidos,
        )
        logger.info(
            "%d candidatos validados restaram após o filtro de histórico e já recomendados.",
            len(candidatos),
        )
        if not candidatos:
            logger.warning(
                "Nenhum candidato validado sobrou (tudo já lido, ou nada "
                "confirmado no Google Books). Caindo para pipeline legado."
            )

        return {
            "candidatos": candidatos,
            "status_por_id": {validado.book.id: validado.status.value for validado in validados},
        }

    def no_buscar_legado(self, estado: EstadoRecomendacao) -> dict:
        progresso("buscar_legado", "Buscando outros livros por palavras-chave…")
        candidatos = self._buscar_legado(estado["user"], estado["goal"], estado["contexto"])
        return {"pipeline": "legado", "candidatos": candidatos, "status_por_id": {}}

    def no_pontuar(self, estado: EstadoRecomendacao) -> dict:
        candidatos = estado["candidatos"]
        progresso("pontuar", f"Comparando {len(candidatos)} livros com o seu perfil…")
        return {
            "top_candidatos": self._pontuar(
                candidatos, estado["user"], estado["contexto"].preferencias
            )
        }

    def no_avaliar(self, estado: EstadoRecomendacao) -> dict:
        top_candidatos = estado["top_candidatos"]
        progresso(
            "avaliar",
            f"Lendo as descrições de {len(top_candidatos)} livros para escolher os melhores…",
        )
        prefixo = "[legado] " if estado["pipeline"] == "legado" else ""
        ranking_candidates, candidatos_por_id = self._para_ranking(
            top_candidatos, estado.get("status_por_id", {})
        )

        try:
            recomendacoes = self._recomendar_via_llm(
                goal=estado["goal"],
                idioma_resposta=estado["user"].idioma_preferido or "pt",
                ranking_candidates=ranking_candidates,
                candidatos_por_id=candidatos_por_id,
                ajustes=estado["contexto"].ajustes,
            )
        except CandidatosRejeitadosError as exc:
            if estado["pipeline"] == "descoberta":
                logger.info("%s Tentando candidatos do pipeline legado.", exc)
            else:
                logger.info("%s%s Nenhuma recomendação será feita.", prefixo, exc)
            return {"desfecho_avaliacao": "rejeitado", "recomendacoes": []}
        except (LlmOutputError, LlmError) as exc:
            logger.warning("%sAvaliação falhou. Usando fallback por score: %s", prefixo, exc)
            return {"desfecho_avaliacao": "falhou"}

        return {
            "desfecho_avaliacao": "aprovado",
            "recomendacoes": recomendacoes,
            "fallback_usado": False,
        }

    def no_fallback_score(self, estado: EstadoRecomendacao) -> dict:
        progresso("fallback_score", "Escolhendo os livros mais compatíveis com o seu perfil…")
        return {
            "recomendacoes": self._fallback_por_score(estado["top_candidatos"]),
            "fallback_usado": True,
        }

    # ---------- etapas ----------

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
            ajustes=resultado.ajustes,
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
                    paginas=livro.paginas,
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

    def _descobrir(
        self,
        objetivo: str,
        perfil: PerfilLeitor | None = None,
        ajustes: list[str] | tuple[str, ...] = (),
    ) -> DiscoveryResult:
        """
        Pede ao LLM uma lista de candidatos (título, autor e gêneros), sem
        nenhum dado externo -- é uma etapa de RECALL.

        Levanta DiscoveryOutputError/LlmError se a chamada ao LLM falhar
        ou não trouxer nada utilizável.
        """
        system_prompt, user_prompt = build_discovery_prompt(objetivo, perfil, ajustes=ajustes)

        raw_output = self.llm.chat_json(system_prompt, user_prompt, schema=DiscoveryResult)

        descoberta: DiscoveryResult = validate_discovery_output(raw_output)

        logger.info(
            "LLM sugeriu %d candidatos na etapa de descoberta.",
            len(descoberta.candidatos),
        )
        return descoberta

    def _validar(self, descoberta: DiscoveryResult) -> list[ValidatedBook]:
        """
        Confirma cada candidato no Google Books (em paralelo) e descarta o
        que não bateu; mantém 'validado' e 'incerto', sem ids repetidos.
        """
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

    def _buscar_legado(
        self,
        user: User,
        goal: UserGoal,
        contexto: ContextoLeitor,
    ) -> list[BookCandidate]:
        """Busca por palavras-chave no Google Books (sem descoberta pelo LLM)."""
        # Os ajustes também orientam a busca ("sobre a Segunda Guerra"...).
        termos_busca = self._extrair_termos_busca(
            "; ".join([goal.objetivo, *contexto.ajustes])
        )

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

        return candidatos_filtrados

    @staticmethod
    def _pontuar(
        candidatos: list[BookCandidate],
        user: User,
        preferencias: list[UserPreference],
    ) -> list[tuple[BookCandidate, float, str]]:
        """Score determinístico; devolve os CANDIDATOS_PARA_LLM melhores."""
        pontuados = [
            (candidate, *score_candidate(candidate, user.idioma_preferido, preferencias))
            for candidate in candidatos
        ]
        pontuados.sort(key=lambda item: item[1], reverse=True)
        return pontuados[:CANDIDATOS_PARA_LLM]

    @staticmethod
    def _para_ranking(
        top_candidatos: list[tuple[BookCandidate, float, str]],
        status_por_id: dict[str, str],
    ) -> tuple[list[RankingCandidate], dict[str, BookCandidate]]:
        """
        Monta o que vai para a avaliação do LLM. Só dados confirmados no
        Google Books -- os gêneros inferidos na descoberta ficam de fora.
        """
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
                status_validacao=status_por_id.get(candidate.id, MatchStatus.VALIDADO.value),
            )
            for candidate, score, motivo in top_candidatos
        ]
        candidatos_por_id = {candidate.id: candidate for candidate, _, _ in top_candidatos}
        return ranking_candidates, candidatos_por_id

    def _recomendar_via_llm(
        self,
        goal: UserGoal,
        idioma_resposta: str,
        ranking_candidates: list[RankingCandidate],
        candidatos_por_id: dict[str, BookCandidate],
        ajustes: list[str] | tuple[str, ...] = (),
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
            decisoes = self._avaliar_em_lote(goal, idioma_resposta, ranking_candidates, ajustes)
            avaliacoes = ((c, decisoes.get(c.id)) for c in ranking_candidates)
        else:
            # Gerador: cada candidato só é avaliado se ainda faltar vaga.
            avaliacoes = (
                (c, self._avaliar_um(goal, idioma_resposta, c, ajustes))
                for c in ranking_candidates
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
                paginas=candidatos_por_id[candidate.id].paginas,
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
        ajustes: list[str] | tuple[str, ...] = (),
    ) -> dict[str, AvaliacaoCandidato]:
        system_prompt, user_prompt = build_batch_evaluation_prompt(
            objetivo_usuario=goal.objetivo,
            idioma_resposta=idioma_resposta,
            candidatos=ranking_candidates,
            nivel_conhecimento=_valor_nivel(goal),
            ajustes=ajustes,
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
        ajustes: list[str] | tuple[str, ...] = (),
    ) -> SingleCandidateResult | None:
        system_prompt, user_prompt = build_single_candidate_prompt(
            objetivo_usuario=goal.objetivo,
            idioma_resposta=idioma_resposta,
            candidato=candidate,
            nivel_conhecimento=_valor_nivel(goal),
            ajustes=ajustes,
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
                paginas=candidate.paginas,
                posicao=posicao,
                score_deterministico=score,
                justificativa=(
                    "Selecionado automaticamente por score de "
                    f"compatibilidade com seu perfil ({motivo})."
                ),
            )
            for posicao, (candidate, score, motivo) in enumerate(melhores, start=1)
        ]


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