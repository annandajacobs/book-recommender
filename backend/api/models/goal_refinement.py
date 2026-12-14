from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from api.database.base import Base

if TYPE_CHECKING:
    from api.models.user_goal import UserGoal


class GoalRefinement(Base):
    """
    Um ajuste feito pelo leitor ao objetivo durante a conversa ("mais
    curto", "sem ser do Tolkien"...). O objetivo é a conversa: seus ajustes,
    rodadas e feedback formam a memória do agente.
    """

    __tablename__ = "goal_refinements"

    id: Mapped[int] = mapped_column(primary_key=True)
    goal_id: Mapped[int] = mapped_column(
        ForeignKey("user_goals.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    texto_original: Mapped[str] = mapped_column(String(1000), nullable=False)
    """O que o leitor digitou."""
    ajuste: Mapped[str] = mapped_column(String(255), nullable=False)
    """Instrução autossuficiente reescrita pelo agente (referências resolvidas)."""
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    goal: Mapped["UserGoal"] = relationship(back_populates="ajustes")
