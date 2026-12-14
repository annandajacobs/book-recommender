from datetime import datetime

from pydantic import BaseModel, ConfigDict, field_validator

from api.models.reading_history import FeedbackLeitura, StatusLeitura


class ReadingHistoryCreate(BaseModel):
    book_id: str
    titulo: str
    autor: str | None = None
    status: StatusLeitura = StatusLeitura.LENDO


class ReadingHistoryUpdate(BaseModel):
    status: StatusLeitura | None = None
    feedback: FeedbackLeitura | None = None
    """null explícito é permitido aqui: limpa o feedback."""

    @field_validator("status")
    @classmethod
    def _rejeitar_status_nulo(cls, valor):
        # status é coluna obrigatória: omitir mantém o atual; null vira 422.
        if valor is None:
            raise ValueError("não pode ser nulo; omita o campo para não alterá-lo")
        return valor


class ReadingHistoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    book_id: str
    titulo: str
    autor: str | None
    status: StatusLeitura
    feedback: FeedbackLeitura | None
    started_at: datetime
    finished_at: datetime | None