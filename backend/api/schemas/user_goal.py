from datetime import datetime

from pydantic import BaseModel, ConfigDict, field_validator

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


class GoalOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    objetivo: str
    nivel_conhecimento: NivelConhecimento
    ativo: bool
    created_at: datetime