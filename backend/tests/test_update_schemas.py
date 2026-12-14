import pytest
from pydantic import ValidationError

from api.models.reading_history import FeedbackLeitura, StatusLeitura
from api.models.user_goal import NivelConhecimento
from api.schemas.reading_history import ReadingHistoryUpdate
from api.schemas.user_goal import GoalUpdate


@pytest.mark.parametrize("campo", ["nivel_conhecimento", "ativo"])
def test_goal_update_rejeita_null_explicito(campo):
    with pytest.raises(ValidationError):
        GoalUpdate.model_validate({campo: None})


def test_goal_update_campo_omitido_nao_entra_no_dump():
    payload = GoalUpdate.model_validate({"ativo": False})
    assert payload.model_dump(exclude_unset=True) == {"ativo": False}


def test_goal_update_aceita_valores_validos():
    payload = GoalUpdate.model_validate({"nivel_conhecimento": "avancado", "ativo": True})
    assert payload.nivel_conhecimento == NivelConhecimento.AVANCADO
    assert payload.ativo is True


def test_reading_history_update_rejeita_status_null():
    with pytest.raises(ValidationError):
        ReadingHistoryUpdate.model_validate({"status": None})


def test_reading_history_update_aceita_feedback_null_para_limpar():
    payload = ReadingHistoryUpdate.model_validate({"feedback": None})
    assert payload.model_dump(exclude_unset=True) == {"feedback": None}


def test_reading_history_update_aceita_valores_validos():
    payload = ReadingHistoryUpdate.model_validate({"status": "concluido", "feedback": "gostou"})
    assert payload.status == StatusLeitura.CONCLUIDO
    assert payload.feedback == FeedbackLeitura.GOSTOU
