import unicodedata
from collections.abc import Iterable
from typing import Protocol

from api.infrastructure.google_books.schemas import BookCandidate


class LivroConhecido(Protocol):
    """Qualquer registro com id do Google Books e título (histórico, recomendação)."""

    book_id: str
    titulo: str


def _normalizar_titulo(titulo: str) -> str:
    texto = unicodedata.normalize("NFKD", titulo.strip().lower())
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return " ".join(texto.split())


def filter_candidates(
    candidates: list[BookCandidate],
    reading_history: Iterable[LivroConhecido],
    ja_recomendados: Iterable[LivroConhecido] = (),
) -> list[BookCandidate]:
    """
    Remove:
    1. Livros que o usuário já tem no histórico de leitura (independente
       do status -- se já está lendo/leu/abandonou, não faz sentido
       recomendar de novo).
    2. Livros já recomendados que não devem voltar (quem chama decide
       quais: mesmo objetivo, recusados, "já li").
    3. Duplicados por id (a API do Google Books às vezes repete edições
       do mesmo livro em resultados diferentes).

    Compara pelo id do Google Books e também pelo título normalizado: a
    mesma obra pode voltar com o id de outra edição.
    """
    conhecidos = [*reading_history, *ja_recomendados]
    ids_excluidos = {livro.book_id for livro in conhecidos}
    titulos_excluidos = {_normalizar_titulo(livro.titulo) for livro in conhecidos}

    vistos: set[str] = set()
    resultado: list[BookCandidate] = []

    for candidate in candidates:
        if candidate.id in ids_excluidos or candidate.id in vistos:
            continue
        if _normalizar_titulo(candidate.titulo) in titulos_excluidos:
            continue

        vistos.add(candidate.id)
        resultado.append(candidate)

    return resultado
