import re
import unicodedata

from api.infrastructure.google_books.schemas import BookCandidate
from api.models.user_preference import UserPreference

PESO_IDIOMA = 1.0
PESO_GENERO_BASE = 4.0
PESO_AVALIACAO = 3.0

NOTA_MINIMA_PARA_BONUS = 3.5
NOTA_MINIMA_ACEITAVEL = 3.0
RATINGS_COUNT_MINIMO_CONFIAVEL = 5
PENALIDADE_AVALIACAO_RUIM = -2.0

# Os gêneros do usuário vêm em português ("ficção científica"), mas as
# categorias do Google Books costumam vir em inglês, no padrão BISAC
# ("Fiction / Science Fiction / General"). Chaves já normalizadas
# (minúsculas, sem acento); valores são termos procurados nas categorias.
SINONIMOS_GENERO: dict[str, tuple[str, ...]] = {
    "ficcao": ("fiction",),
    "ficcao cientifica": ("science fiction",),
    "fantasia": ("fantasy",),
    "romance": ("romance",),
    "terror": ("horror",),
    "suspense": ("suspense", "thriller"),
    "thriller": ("thriller", "suspense"),
    "misterio": ("mystery", "detective"),
    "policial": ("crime", "mystery", "detective"),
    "distopia": ("dystopian",),
    "aventura": ("adventure",),
    "ficcao historica": ("historical",),
    "classicos": ("classics",),
    "drama": ("drama",),
    "humor": ("humor",),
    "quadrinhos": ("comics", "graphic novels"),
    "infantil": ("juvenile",),
    "juvenil": ("young adult", "juvenile"),
    "poesia": ("poetry",),
    "biografia": ("biography", "autobiography"),
    "autobiografia": ("autobiography", "biography"),
    "memorias": ("memoir", "biography"),
    "historia": ("history",),
    "true crime": ("true crime",),
    "autoajuda": ("self-help",),
    "filosofia": ("philosophy",),
    "psicologia": ("psychology",),
    "sociologia": ("social science",),
    "politica": ("political science",),
    "economia": ("economics",),
    "negocios": ("business",),
    "ciencia": ("science",),
    "tecnologia": ("technology", "computers"),
    "programacao": ("computers", "programming"),
    "religiao": ("religion",),
    "espiritualidade": ("spirituality", "religion"),
    "educacao": ("education",),
    "saude": ("health",),
    "culinaria": ("cooking",),
    "arte": ("art",),
}


def _normalizar(texto: str) -> str:
    texto = unicodedata.normalize("NFKD", texto.strip().lower())
    return "".join(c for c in texto if not unicodedata.combining(c))


def genero_combina(genero: str, categorias: list[str]) -> bool:
    """
    True se o gênero do usuário aparece nas categorias do livro, pelo nome
    original (normalizado) ou por um sinônimo em inglês. Compara por
    palavra inteira para evitar falsos positivos ("art" em "smart").
    """
    nome = _normalizar(genero)
    if not nome:
        return False

    termos = {nome, *SINONIMOS_GENERO.get(nome, ())}
    padroes = [re.compile(rf"\b{re.escape(termo)}\b") for termo in termos]

    return any(
        padrao.search(_normalizar(categoria))
        for categoria in categorias
        for padrao in padroes
    )


def score_candidate(
    candidate: BookCandidate,
    idioma_preferido: str | None,
    preferencias: list[UserPreference],
) -> tuple[float, str]:
    """
    Calcula um score determinístico e uma explicação curta.
    Não usa LLM -- é a base objetiva que o LLM recebe para ancorar seu
    julgamento, em vez de avaliar do zero.
    """
    score = 1.0
    motivos = []

    if idioma_preferido and candidate.idioma:
        idioma_candidato = candidate.idioma.split("-")[0].lower()
        idioma_alvo = idioma_preferido.split("-")[0].lower()

        if idioma_candidato == idioma_alvo:
            score += PESO_IDIOMA
            motivos.append("idioma compatível")
        else:
            motivos.append(f"idioma diferente do preferido ({candidate.idioma})")

    # Categorias do Google + gêneros que o LLM atribuiu na descoberta.
    generos_do_livro = [*candidate.categorias, *candidate.generos_inferidos]
    for pref in preferencias:
        if genero_combina(pref.genero, generos_do_livro):
            score += PESO_GENERO_BASE * pref.peso
            motivos.append(f"match com gênero favorito '{pref.genero}'")

    if candidate.average_rating is not None and candidate.ratings_count is not None:
        if (
            candidate.ratings_count >= RATINGS_COUNT_MINIMO_CONFIAVEL
            and candidate.average_rating < NOTA_MINIMA_ACEITAVEL
        ):
            score += PENALIDADE_AVALIACAO_RUIM
            motivos.append(
                f"avaliação baixa ({candidate.average_rating}★, "
                f"{candidate.ratings_count} avaliações)"
            )
        elif candidate.average_rating >= NOTA_MINIMA_PARA_BONUS:
            proporcao = (candidate.average_rating - NOTA_MINIMA_PARA_BONUS) / (
                5.0 - NOTA_MINIMA_PARA_BONUS
            )
            score += PESO_AVALIACAO * proporcao
            motivos.append(
                f"bem avaliado ({candidate.average_rating}★, "
                f"{candidate.ratings_count} avaliações)"
            )

    motivo_final = "; ".join(motivos) if motivos else "sem matches fortes de perfil"

    return round(score, 2), motivo_final
