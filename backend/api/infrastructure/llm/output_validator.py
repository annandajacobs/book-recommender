import json
import logging

from pydantic import ValidationError

from api.infrastructure.llm.schemas import (
    AvaliacaoCandidato,
    AvaliacaoLoteResult,
    DiscoveryResult,
    RankingCandidate,
    SingleCandidateResult,
)

logger = logging.getLogger(__name__)


class LlmOutputError(Exception):
    """Levantada quando a saída do LLM é inválida ou cita livro inexistente."""


class DiscoveryOutputError(Exception):
    """Levantada quando a saída da etapa de descoberta é inválida ou vazia."""


def validate_batch_evaluation_output(
    raw_output: str,
    candidatos: list[RankingCandidate],
) -> dict[str, AvaliacaoCandidato]:
    """
    Valida a avaliação em lote e devolve as decisões indexadas por id.

    - JSON inválido ou fora do schema -> LlmOutputError (quem chama cai
      no fallback por score).
    - 'id' que não estava entre os candidatos é IGNORADO (e logado): nunca
      aceitamos um livro que o LLM "lembrou" e não veio do Google Books,
      mas um id inventado não invalida as decisões corretas.
    - Candidato sem decisão é tratado por quem chama como "não atende".
    - Se o mesmo id vier repetido, vale a primeira decisão.
    """
    try:
        data = json.loads(raw_output)
    except json.JSONDecodeError as e:
        raise LlmOutputError(f"Resposta do LLM não é um JSON válido: {e}") from e

    try:
        result = AvaliacaoLoteResult.model_validate(data)
    except ValidationError as e:
        raise LlmOutputError(f"JSON não bate com o schema esperado: {e}") from e

    ids_validos = {c.id for c in candidatos}
    decisoes: dict[str, AvaliacaoCandidato] = {}

    for avaliacao in result.avaliacoes:
        if avaliacao.id not in ids_validos:
            logger.warning("LLM avaliou um id fora dos candidatos: %s", avaliacao.id)
            continue
        decisoes.setdefault(avaliacao.id, avaliacao)

    if not decisoes:
        raise LlmOutputError("LLM não avaliou nenhum dos candidatos enviados.")

    return decisoes


MAX_GENEROS_POR_CANDIDATO = 3
GENERO_MAX_CHARS = 50


def _normalizar_generos(generos: list[str]) -> list[str]:
    """Minúsculas, espaços colapsados, sem vazios nem repetidos, no máximo 3."""
    normalizados: list[str] = []
    for genero in generos:
        nome = " ".join(genero.split()).lower()[:GENERO_MAX_CHARS]
        if nome and nome not in normalizados:
            normalizados.append(nome)
    return normalizados[:MAX_GENEROS_POR_CANDIDATO]


def validate_discovery_output(raw_output: str) -> DiscoveryResult:
    """
    Valida a saída da etapa de descoberta (recall).

    Diferente do ranking, aqui não há IDs para checar contra nada --
    título/autor ainda não foram confrontados com o Google Books.
    Essa validação garante só que o formato está correto e que a
    lista não é trivialmente vazia/duplicada.

    Levanta DiscoveryOutputError se o JSON for inválido, não bater com
    o schema, ou não sobrar nenhum candidato após deduplicar.
    """
    try:
        data = json.loads(raw_output)
    except json.JSONDecodeError as e:
        raise DiscoveryOutputError(
            f"Resposta de descoberta do LLM não é um JSON válido: {e}"
        ) from e

    try:
        result = DiscoveryResult.model_validate(data)
    except ValidationError as e:
        raise DiscoveryOutputError(
            f"JSON de descoberta não bate com o schema esperado: {e}"
        ) from e

    vistos: set[tuple[str, str]] = set()
    candidatos_unicos = []

    for candidato in result.candidatos:
        titulo_norm = candidato.titulo.strip().lower()
        autor_norm = (candidato.autor or "").strip().lower()

        if not titulo_norm:
            continue

        chave = (titulo_norm, autor_norm)
        if chave in vistos:
            continue

        vistos.add(chave)
        candidatos_unicos.append(
            candidato.model_copy(update={"generos": _normalizar_generos(candidato.generos)})
        )

    if not candidatos_unicos:
        raise DiscoveryOutputError(
            "LLM não retornou nenhum candidato utilizável na descoberta."
        )

    return DiscoveryResult(candidatos=candidatos_unicos)


def validate_single_candidate_output(raw_output: str) -> SingleCandidateResult:
    """
    Valida a saída do LLM para avaliação de um único candidato.

    Levanta LlmOutputError se o JSON for inválido ou não bater com o
    schema esperado.
    """
    try:
        data = json.loads(raw_output)
    except json.JSONDecodeError as e:
        raise LlmOutputError(f"Resposta do LLM não é um JSON válido: {e}") from e

    try:
        return SingleCandidateResult.model_validate(data)
    except ValidationError as e:
        raise LlmOutputError(f"JSON não bate com o schema esperado: {e}") from e