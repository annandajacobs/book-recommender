"""historico de leitura sem livros repetidos

Revision ID: 938493cb765e
Revises: 249d0929f806
Create Date: 2026-12-15 00:09:09.317749

"""
from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = '938493cb765e'
down_revision: str | Sequence[str] | None = '249d0929f806'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    # Antes da restrição, remove repetições já gravadas. De cada grupo
    # (leitor, livro) fica a entrada com mais informação: a que tem feedback,
    # depois a que saiu de "lendo" e, no empate, a mais antiga.
    op.execute(
        """
        DELETE FROM reading_history
        WHERE id NOT IN (
            SELECT DISTINCT ON (user_id, book_id) id
            FROM reading_history
            ORDER BY user_id, book_id,
                     (feedback IS NOT NULL) DESC,
                     (status <> 'LENDO') DESC,
                     id ASC
        )
        """
    )
    op.create_unique_constraint(
        'uq_reading_history_user_book', 'reading_history', ['user_id', 'book_id']
    )


def downgrade() -> None:
    """Downgrade schema."""
    # As repetições removidas no upgrade não voltam.
    op.drop_constraint('uq_reading_history_user_book', 'reading_history', type_='unique')
