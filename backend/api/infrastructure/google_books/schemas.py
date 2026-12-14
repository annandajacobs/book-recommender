from pydantic import BaseModel


class BookCandidate(BaseModel):
    """
    Representação normalizada de um livro, independente do formato bruto
    da API do Google Books. O resto do sistema (filtros, scoring, LLM)
    trabalha só com este schema.
    """

    id: str
    titulo: str
    autor: str | None = None
    idioma: str | None = None
    paginas: int | None = None
    categorias: list[str] = []
    descricao: str | None = None
    thumbnail: str | None = None
    print_type: str | None = None
    average_rating: float | None = None
    ratings_count: int | None = None
    generos_inferidos: list[str] = []
    """Gêneros atribuídos pelo LLM na descoberta (não vêm do Google Books).
    O Google costuma devolver só "Fiction" (ou nada) para edições em
    português; estes gêneros completam o match com as preferências no
    score. Ficam fora de `categorias` para não se misturarem a dado real."""