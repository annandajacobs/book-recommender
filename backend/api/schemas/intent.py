from enum import Enum

from pydantic import BaseModel, Field, field_validator

from api.models.user_goal import NivelConhecimento


class IntentModo(str, Enum):
    """Modo selecionado no composer. Define o TIPO da entrada."""

    OBJETIVO = "objetivo"
    GENERO = "genero"


class IntentTipo(str, Enum):
    """No modo 'objetivo', se a mensagem abre um pedido novo ou ajusta o atual."""

    NOVO_OBJETIVO = "novo_objetivo"
    AJUSTE = "ajuste"


class IntentRequest(BaseModel):
    texto: str = Field(max_length=1000)
    modo: IntentModo
    goal_id: int | None = None
    """Objetivo da conversa em andamento. Com ele, o agente pode tratar a
    mensagem como um ajuste ("mais curto", "o segundo parece bom, algo assim")."""

    @field_validator("texto")
    @classmethod
    def texto_nao_vazio(cls, valor: str) -> str:
        valor = valor.strip()
        if not valor:
            raise ValueError("O texto não pode ser vazio")
        return valor


class GeneroInferido(BaseModel):
    genero: str
    peso: float = Field(ge=0.0, le=1.0)


class IntentOut(BaseModel):
    modo: IntentModo
    interpretado_por_llm: bool
    """False quando o LLM falhou e o texto foi usado de forma literal."""

    # modo == "objetivo"
    tipo: IntentTipo = IntentTipo.NOVO_OBJETIVO
    ajuste: str | None = None
    """Quando tipo == "ajuste": instrução autossuficiente, com referências resolvidas."""
    objetivo: str | None = None
    nivel_conhecimento: NivelConhecimento | None = None

    # modo == "genero"
    generos: list[GeneroInferido] = []
