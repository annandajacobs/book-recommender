from fastapi import APIRouter, Depends

from api.core.deps import get_current_user
from api.models.user import User
from api.schemas.intent import IntentOut, IntentRequest
from api.services.intent_service import IntentService

router = APIRouter(prefix="/api/v1/intent", tags=["intent"])


@router.post("/interpret", response_model=IntentOut)
def interpret_intent(
    payload: IntentRequest,
    _: User = Depends(get_current_user),
):
    """Interpreta texto livre conforme o modo do composer ('objetivo' ou 'genero')."""
    return IntentService().interpretar(payload.texto, payload.modo)