import logging
import re

from api.infrastructure.llm.client import LlmClient, LlmError, create_llm_client
from api.infrastructure.llm.intent_prompt import (
    build_genre_intent_prompt,
    build_goal_intent_prompt,
)
from api.infrastructure.llm.intent_validator import (
    GENERO_MAX_CHARS,
    MAX_GENEROS,
    OBJETIVO_MAX_CHARS,
    PESO_PADRAO,
    IntentOutputError,
    validate_genre_intent_output,
    validate_goal_intent_output,
)
from api.infrastructure.llm.schemas import GenreIntentResult, GoalIntentResult
from api.models.user_goal import NivelConhecimento
from api.schemas.intent import GeneroInferido, IntentModo, IntentOut

logger = logging.getLogger(__name__)

_SEPARADORES_GENERO = re.compile(r"[,;/\n]|\s+e\s+", flags=re.IGNORECASE)


class IntentService:
    """
    Interpreta linguagem natural para inferir a intenção do usuário.

    O TIPO da entrada vem do modo escolhido no composer ('objetivo' ou
    'genero'): o modo seleciona o prompt e o schema de saída. O LLM não
    precisa adivinhar o que o usuário queria fazer, só extrair os campos.

    Se o LLM falhar, o texto é usado de forma literal (comportamento
    anterior ao recurso) -- a interpretação melhora a entrada, mas nunca
    deve impedir o usuário de seguir.
    """

    def __init__(self, llm: LlmClient | None = None):
        self.llm = llm or create_llm_client()

    def interpretar(self, texto: str, modo: IntentModo) -> IntentOut:
        if modo == IntentModo.OBJETIVO:
            return self._interpretar_objetivo(texto)
        return self._interpretar_genero(texto)

    def _interpretar_objetivo(self, texto: str) -> IntentOut:
        try:
            system_prompt, user_prompt = build_goal_intent_prompt(texto)
            raw_output = self.llm.chat_json(system_prompt, user_prompt, schema=GoalIntentResult)
            resultado = validate_goal_intent_output(raw_output)
        except (IntentOutputError, LlmError) as exc:
            logger.warning("Interpretação de objetivo falhou. Usando texto literal: %s", exc)
            return IntentOut(
                modo=IntentModo.OBJETIVO,
                interpretado_por_llm=False,
                objetivo=texto[:OBJETIVO_MAX_CHARS],
            )

        logger.info("Objetivo interpretado: %s", resultado)

        return IntentOut(
            modo=IntentModo.OBJETIVO,
            interpretado_por_llm=True,
            objetivo=resultado.objetivo,
            nivel_conhecimento=(
                NivelConhecimento(resultado.nivel_conhecimento)
                if resultado.nivel_conhecimento
                else None
            ),
        )

    def _interpretar_genero(self, texto: str) -> IntentOut:
        try:
            system_prompt, user_prompt = build_genre_intent_prompt(texto)
            raw_output = self.llm.chat_json(system_prompt, user_prompt, schema=GenreIntentResult)
            resultado = validate_genre_intent_output(raw_output)
        except (IntentOutputError, LlmError) as exc:
            logger.warning("Interpretação de gêneros falhou. Usando texto literal: %s", exc)
            return IntentOut(
                modo=IntentModo.GENERO,
                interpretado_por_llm=False,
                generos=self._generos_literais(texto),
            )

        logger.info("Gêneros interpretados: %s", resultado)

        return IntentOut(
            modo=IntentModo.GENERO,
            interpretado_por_llm=True,
            generos=[GeneroInferido(genero=g.genero, peso=g.peso) for g in resultado.generos],
        )

    @staticmethod
    def _generos_literais(texto: str) -> list[GeneroInferido]:
        """Fallback sem LLM: quebra o texto por vírgula, ';', '/' e ' e '."""
        partes = (parte.strip().lower()[:GENERO_MAX_CHARS] for parte in _SEPARADORES_GENERO.split(texto))
        unicos = dict.fromkeys(parte for parte in partes if parte)
        return [GeneroInferido(genero=g, peso=PESO_PADRAO) for g in list(unicos)[:MAX_GENEROS]]