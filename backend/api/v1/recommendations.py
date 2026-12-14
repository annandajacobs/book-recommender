import json
import logging
from collections.abc import Iterator
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session, selectinload

from api.core.deps import get_current_user
from api.database.session import get_db
from api.models.recommendation import RecommendationRun, RecommendedItem
from api.models.user import User
from api.models.user_goal import UserGoal
from api.schemas.recommendation import (
    FeedbackUpdate,
    RecommendationOut,
    RecommendationRequest,
    RecommendedBook,
)
from api.services.recommendation_service import (
    NoBooksFoundError,
    RecommendationService,
    item_para_saida,
    run_para_saida,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/recommendations", tags=["recommendations"])


def get_recommendation_service(db: Session = Depends(get_db)) -> RecommendationService:
    """Dependência própria para os testes poderem trocar LLM/Google Books."""
    return RecommendationService(db)


@router.post("/", response_model=RecommendationOut, status_code=status.HTTP_201_CREATED)
def create_recommendations(
    payload: RecommendationRequest = RecommendationRequest(),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    service: RecommendationService = Depends(get_recommendation_service),
):
    """Gera uma nova rodada de recomendações e a salva.

    Livros já recomendados para o mesmo objetivo, e os marcados como
    "não me interessa" ou "já li" em qualquer objetivo, não voltam.
    """
    goal = _resolver_objetivo(payload.goal_id, db, current_user)

    try:
        return service.recommend(current_user, goal)
    except NoBooksFoundError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e)) from e


@router.post("/stream")
def stream_recommendations(
    payload: RecommendationRequest = RecommendationRequest(),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    service: RecommendationService = Depends(get_recommendation_service),
):
    """Como POST /, mas transmite o progresso de cada etapa (Server-Sent Events).

    Eventos, em ordem:
    - `progresso` (zero ou mais): {"etapa": "...", "mensagem": "..."}
    - `resultado` (no sucesso): o mesmo corpo de POST /, já salvo
    - `erro` (na falha): {"detail": "...", "status": 404 | 500}

    Erros de objetivo (400/404) são respondidos antes do stream começar,
    como no POST /.
    """
    goal = _resolver_objetivo(payload.goal_id, db, current_user)

    def eventos() -> Iterator[str]:
        try:
            for tipo, dados in service.recommend_stream(current_user, goal):
                if tipo == "progresso":
                    yield _sse("progresso", dados)
                else:
                    yield _sse("resultado", dados.model_dump(mode="json"))
        except NoBooksFoundError as e:
            yield _sse("erro", {"detail": str(e), "status": status.HTTP_404_NOT_FOUND})
        except Exception:
            # O status HTTP (200) já foi enviado: o erro vai como evento.
            logger.exception("Falha ao gerar recomendações (stream).")
            yield _sse(
                "erro",
                {
                    "detail": "Erro inesperado ao gerar recomendações. Tente de novo.",
                    "status": status.HTTP_500_INTERNAL_SERVER_ERROR,
                },
            )

    return StreamingResponse(
        eventos(),
        media_type="text/event-stream",
        # Sem cache nem buffer de proxy: cada evento deve chegar na hora.
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


def _sse(evento: str, dados: dict) -> str:
    return f"event: {evento}\ndata: {json.dumps(dados, ensure_ascii=False)}\n\n"


@router.get("/historico", response_model=list[RecommendationOut])
def list_recommendation_runs(
    goal_id: int | None = Query(None, description="Filtra pelas rodadas de um objetivo"),
    limit: int = Query(10, ge=1, le=50),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Rodadas anteriores, da mais recente para a mais antiga."""
    query = (
        db.query(RecommendationRun)
        .options(selectinload(RecommendationRun.itens))
        .filter(RecommendationRun.user_id == current_user.id)
    )
    if goal_id is not None:
        query = query.filter(RecommendationRun.goal_id == goal_id)

    runs = query.order_by(RecommendationRun.created_at.desc(), RecommendationRun.id.desc())
    return [run_para_saida(run) for run in runs.limit(limit).all()]


@router.patch("/itens/{item_id}", response_model=RecommendedBook)
def update_recommendation_feedback(
    item_id: int,
    payload: FeedbackUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Registra (ou desfaz, com null) o feedback do usuário sobre um livro recomendado."""
    item = (
        db.query(RecommendedItem)
        .filter(RecommendedItem.id == item_id, RecommendedItem.user_id == current_user.id)
        .first()
    )
    if not item:
        raise HTTPException(status_code=404, detail="Recomendação não encontrada")

    item.feedback = payload.feedback
    item.feedback_at = datetime.now(UTC) if payload.feedback else None
    db.commit()
    db.refresh(item)
    return item_para_saida(item)


def _resolver_objetivo(goal_id: int | None, db: Session, current_user: User) -> UserGoal:
    query = db.query(UserGoal).filter(UserGoal.user_id == current_user.id)

    if goal_id is not None:
        goal = query.filter(UserGoal.id == goal_id).first()
        if not goal:
            raise HTTPException(status_code=404, detail="Objetivo não encontrado")
        return goal

    goal = (
        query.filter(UserGoal.ativo.is_(True)).order_by(UserGoal.created_at.desc()).first()
    )
    if not goal:
        raise HTTPException(
            status_code=400,
            detail="Você não tem nenhum objetivo ativo. Crie um em POST /api/v1/goals/ primeiro.",
        )
    return goal
