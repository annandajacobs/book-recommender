import enum
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from api.database.base import Base

if TYPE_CHECKING:
    from api.models.user import User


class FeedbackRecomendacao(str, enum.Enum):
    INTERESSA = "interessa"
    NAO_INTERESSA = "nao_interessa"
    JA_LI = "ja_li"


class RecommendationRun(Base):
    """Uma rodada de recomendação: o que foi pedido e como foi atendido."""

    __tablename__ = "recommendation_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # SET NULL: apagar o objetivo não apaga o histórico de recomendações.
    goal_id: Mapped[int | None] = mapped_column(
        ForeignKey("user_goals.id", ondelete="SET NULL"), nullable=True, index=True
    )
    objetivo: Mapped[str] = mapped_column(String(255), nullable=False)
    """Cópia do texto do objetivo no momento da rodada."""
    pipeline: Mapped[str] = mapped_column(String(20), nullable=False)
    fallback_usado: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    ajustes: Mapped[list[str]] = mapped_column(
        JSON, nullable=False, default=list
    )
    """Ajustes da conversa que valiam nesta rodada (cópia)."""
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    user: Mapped["User"] = relationship(back_populates="recommendation_runs")
    itens: Mapped[list["RecommendedItem"]] = relationship(
        back_populates="run",
        cascade="all, delete-orphan",
        order_by="RecommendedItem.posicao",
    )


class RecommendedItem(Base):
    """Um livro recomendado numa rodada, com o feedback do usuário."""

    __tablename__ = "recommended_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(
        ForeignKey("recommendation_runs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # Redundante com run.user_id, mas permite checar dono e excluir livros
    # já recomendados sem join.
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )

    book_id: Mapped[str] = mapped_column(String(50), nullable=False)
    titulo: Mapped[str] = mapped_column(String(500), nullable=False)
    autor: Mapped[str | None] = mapped_column(String(255), nullable=True)
    thumbnail: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    categorias: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    average_rating: Mapped[float | None] = mapped_column(Float, nullable=True)
    ratings_count: Mapped[int | None] = mapped_column(nullable=True)
    paginas: Mapped[int | None] = mapped_column(nullable=True)
    posicao: Mapped[int] = mapped_column(nullable=False)
    score_deterministico: Mapped[float] = mapped_column(Float, nullable=False)
    justificativa: Mapped[str] = mapped_column(Text, nullable=False)
    status_validacao: Mapped[str] = mapped_column(String(20), nullable=False)

    feedback: Mapped[FeedbackRecomendacao | None] = mapped_column(
        Enum(FeedbackRecomendacao, name="feedback_recomendacao_enum"), nullable=True
    )
    feedback_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    run: Mapped["RecommendationRun"] = relationship(back_populates="itens")
