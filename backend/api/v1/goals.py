from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from api.core.deps import get_current_user
from api.database.session import get_db
from api.models.goal_refinement import GoalRefinement
from api.models.user import User
from api.models.user_goal import UserGoal
from api.schemas.user_goal import (
    AjusteCreate,
    AjusteOut,
    GoalCreate,
    GoalOut,
    GoalUpdate,
)

router = APIRouter(prefix="/api/v1/goals", tags=["goals"])


def _desativar_outros(db: Session, user_id: int, manter_id: int | None = None) -> None:
    """Só um objetivo fica ativo por vez: desativa os demais (sem commit)."""
    query = db.query(UserGoal).filter(UserGoal.user_id == user_id, UserGoal.ativo.is_(True))
    if manter_id is not None:
        query = query.filter(UserGoal.id != manter_id)
    query.update({UserGoal.ativo: False}, synchronize_session="fetch")


@router.post("/", response_model=GoalOut, status_code=status.HTTP_201_CREATED)
def create_goal(
    payload: GoalCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    # O objetivo novo passa a ser o ativo.
    _desativar_outros(db, current_user.id)
    goal = UserGoal(user_id=current_user.id, ativo=True, **payload.model_dump())
    db.add(goal)
    db.commit()
    db.refresh(goal)
    return goal


@router.get("/", response_model=list[GoalOut])
def list_goal(
    apenas_ativos: bool = True,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    query = db.query(UserGoal).filter(UserGoal.user_id == current_user.id)
    if apenas_ativos:
        query = query.filter(UserGoal.ativo.is_(True))
    return query.all()


def _get_owned_goal(goal_id: int, db: Session, current_user: User) -> UserGoal:
    goal = (
        db.query(UserGoal)
        .filter(UserGoal.id == goal_id, UserGoal.user_id == current_user.id)
        .first()
    )
    if not goal:
        raise HTTPException(status_code=404, detail="Objetivo não encontrado.")
    return goal

@router.patch("/{goal_id}", response_model=GoalOut)
def update_goal(
    goal_id: int,
    payload: GoalUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    goal = _get_owned_goal(goal_id, db, current_user)
    campos = payload.model_dump(exclude_unset=True)
    if campos.get("ativo"):
        _desativar_outros(db, current_user.id, manter_id=goal.id)
    for field, value in campos.items():
        setattr(goal, field, value)
    db.commit()
    db.refresh(goal)
    return goal


@router.post("/{goal_id}/ativar", response_model=GoalOut)
def activate_goal(
    goal_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Torna este o objetivo ativo, desativando os demais na mesma transação."""
    goal = _get_owned_goal(goal_id, db, current_user)
    _desativar_outros(db, current_user.id, manter_id=goal.id)
    goal.ativo = True
    db.commit()
    db.refresh(goal)
    return goal


@router.delete("/{goal_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_goal(
    goal_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    goal = _get_owned_goal(goal_id, db, current_user)
    db.delete(goal)
    db.commit()


# ---------- ajustes: a memória da conversa sobre um objetivo ----------


@router.get("/{goal_id}/ajustes", response_model=list[AjusteOut])
def list_ajustes(
    goal_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return _get_owned_goal(goal_id, db, current_user).ajustes


@router.post(
    "/{goal_id}/ajustes",
    response_model=AjusteOut,
    status_code=status.HTTP_201_CREATED,
)
def create_ajuste(
    goal_id: int,
    payload: AjusteCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Registra um ajuste ao objetivo; as próximas rodadas passam a considerá-lo."""
    goal = _get_owned_goal(goal_id, db, current_user)
    ajuste = GoalRefinement(goal_id=goal.id, user_id=current_user.id, **payload.model_dump())
    db.add(ajuste)
    db.commit()
    db.refresh(ajuste)
    return ajuste


@router.delete("/{goal_id}/ajustes/{ajuste_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_ajuste(
    goal_id: int,
    ajuste_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    goal = _get_owned_goal(goal_id, db, current_user)
    ajuste = (
        db.query(GoalRefinement)
        .filter(GoalRefinement.id == ajuste_id, GoalRefinement.goal_id == goal.id)
        .first()
    )
    if not ajuste:
        raise HTTPException(status_code=404, detail="Ajuste não encontrado.")
    db.delete(ajuste)
    db.commit()
