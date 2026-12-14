from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from api.models.user_goal import NivelConhecimento


class GoalCreate(BaseModel):
    objetivo: str
    nivel_conhecimento: NivelConhecimento = NivelConhecimento.INICIANTE


class GoalUpdate(BaseModel):
    nivel_conhecimento: NivelConhecimento | None = None
    ativo: bool | None = None

    @field_validator("nivel_conhecimento", "ativo")
    @classmethod
    def _rejeitar_nulo(cls, valor):
        # Só roda para campos enviados (defaults não são validados): omitir
        # o campo mantém o valor atual; null explícito vira 422 em vez de
        # tentar gravar NULL numa coluna obrigatória.
        if valor is None:
            raise ValueError("não pode ser nulo; omita o campo para não alterá-lo")
        return valor


class AjusteCreate(BaseModel):
    texto_original: str = Field(max_length=1000)
    ajuste: str = Field(max_length=255)

    @field_validator("texto_original", "ajuste")
    @classmethod
    def _nao_vazio(cls, valor: str) -> str:
        valor = " ".join(valor.split())
        if not valor:
            raise ValueError("não pode ser vazio")
        return valor


class AjusteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    texto_original: str
    ajuste: str
    created_at: datetime


class GoalOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    objetivo: str
    nivel_conhecimento: NivelConhecimento
    ativo: bool
    created_at: datetime
    ajustes: list[AjusteOut] = []