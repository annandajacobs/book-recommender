from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from api.core.deps import get_current_user
from api.database.session import get_db
from api.models.user import User
from api.schemas.intent import IntentModo, IntentOut, IntentRequest
from api.services.intent_service import IntentService, carregar_conversa

router = APIRouter(prefix="/api/v1/intent", tags=["intent"])


def get_intent_service() -> IntentService:
    return IntentService()


@router.post("/interpret", response_model=IntentOut)
def interpret_intent(
    payload: IntentRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    service: IntentService = Depends(get_intent_service),
):
    """
    Interpreta texto livre conforme o modo do composer ('objetivo' ou 'genero').

    No modo 'objetivo', com `goal_id` (a conversa em andamento), o agente
    decide se a mensagem é um ajuste desse objetivo (tipo "ajuste") ou um
    pedido novo (tipo "novo_objetivo").
    """
    conversa = None
    if payload.modo == IntentModo.OBJETIVO and payload.goal_id is not None:
        conversa = carregar_conversa(db, current_user.id, payload.goal_id)
        if conversa is None:
            raise HTTPException(status_code=404, detail="Objetivo não encontrado.")

    return service.interpretar(payload.texto, payload.modo, conversa)
