import json
import math
import unicodedata
from typing import Any

from pydantic import ValidationError

from api.infrastructure.llm.schemas import (
    ConversaIntentResult,
    GenreIntentRaw,
    GenreIntentResult,
    GenreItem,
    GoalIntentResult,
)

OBJETIVO_MAX_CHARS = 255
AJUSTE_MAX_CHARS = 255
TIPOS_CONVERSA = {"ajuste", "novo_objetivo"}
GENERO_MAX_CHARS = 100
MAX_GENEROS = 5
PESO_PADRAO = 0.6
NIVEIS_VALIDOS = {"iniciante", "intermediario", "avancado"}


class IntentOutputError(Exception):
    """Levantada quando a saída do LLM na interpretação de intenção é inválida ou vazia."""


def _carregar_json(raw_output: str) -> Any:
    try:
        return json.loads(raw_output)
    except json.JSONDecodeError as e:
        raise IntentOutputError(f"Resposta não é um JSON válido: {e}") from e


def _sem_acento(valor: str) -> str:
    decomposto = unicodedata.normalize("NFD", valor)
    return "".join(c for c in decomposto if unicodedata.category(c) != "Mn")

def _normalizar_nivel(valor: str | None) -> str | None:
    if not valor:
        return None
    nivel = _sem_acento(valor.strip().lower())
    return nivel if nivel in NIVEIS_VALIDOS else None


def _normalizar_peso(valor: Any) -> float:
    try:
        peso = float(valor)
    except (TypeError, ValueError):
        return PESO_PADRAO
    if math.isnan(peso):
        return PESO_PADRAO
    return round(min(1.0, max(0.0, peso)), 2)


def validate_goal_intent_output(raw_output: str) -> GoalIntentResult:
    data = _carregar_json(raw_output)

    try:
        result = GoalIntentResult.model_validate(data)
    except ValidationError as e:
        raise IntentOutputError(f"JSON não bate com o schema esperado: {e}") from e

    objetivo = " ".join(result.objetivo.split())[:OBJETIVO_MAX_CHARS].rstrip()
    if not objetivo:
        raise IntentOutputError("LLM devolveu um objetivo vazio")

    return GoalIntentResult(
        objetivo=objetivo,
        nivel_conhecimento=_normalizar_nivel(result.nivel_conhecimento),
    )


def _texto_curto(valor: str | None, limite: int) -> str:
    return " ".join((valor or "").split())[:limite].rstrip()


def validate_conversation_intent_output(raw_output: str) -> ConversaIntentResult:
    data = _carregar_json(raw_output)

    try:
        result = ConversaIntentResult.model_validate(data)
    except ValidationError as e:
        raise IntentOutputError(f"JSON não bate com o schema esperado: {e}") from e

    tipo = _sem_acento(result.tipo.strip().lower()).replace(" ", "_")
    if tipo not in TIPOS_CONVERSA:
        raise IntentOutputError(f"Tipo de mensagem desconhecido: {result.tipo!r}")

    if tipo == "ajuste":
        ajuste = _texto_curto(result.ajuste, AJUSTE_MAX_CHARS)
        if not ajuste:
            raise IntentOutputError("LLM classificou como ajuste, mas não escreveu o ajuste")
        return ConversaIntentResult(tipo=tipo, ajuste=ajuste)

    objetivo = _texto_curto(result.objetivo, OBJETIVO_MAX_CHARS)
    if not objetivo:
        raise IntentOutputError("LLM classificou como novo objetivo, mas o objetivo veio vazio")
    return ConversaIntentResult(
        tipo=tipo,
        objetivo=objetivo,
        nivel_conhecimento=_normalizar_nivel(result.nivel_conhecimento),
    )


def validate_genre_intent_output(raw_output: str) -> GenreIntentResult:
    data = _carregar_json(raw_output)

    try:
        bruto = GenreIntentRaw.model_validate(data)
    except ValidationError as e:
        raise IntentOutputError(f"JSON não bate com o schema esperado: {e}") from e

    vistos: set[str] = set()
    generos: list[GenreItem] = []

    for item in bruto.generos:
        nome, peso = (item, None) if isinstance(item, str) else (item.genero, item.peso)
        nome = " ".join(nome.split()).lower()[:GENERO_MAX_CHARS].strip()

        if not nome or nome in vistos:
            continue

        vistos.add(nome)
        generos.append(GenreItem(genero=nome, peso=_normalizar_peso(peso)))

        if len(generos) >= MAX_GENEROS:
            break

    if not generos:
        raise IntentOutputError("Nenhum gênero identificado pelo LLM")

    return GenreIntentResult(generos=generos)
