import json

from api.infrastructure.llm.schemas import RankingCandidate

# Critérios de julgamento compartilhados pelos modos individual e em lote,
# para que os dois decidam "atende_objetivo" da mesma forma.
REGRAS_AVALIACAO = """
O candidato já foi CONFIRMADO no Google Books -- título, autor,
descrição e categorias vieram de um registro real, não de memória.
O campo "status_validacao" indica quão forte foi essa confirmação:
"validado" (alta confiança) ou "incerto" (confiança menor -- só marque
"atende_objetivo": true nesse caso se houver evidência forte na
descrição, além da própria confirmação de título/autor).

REGRAS OBRIGATÓRIAS:

1. Não invente informações sobre a obra -- use somente os dados
   fornecidos.

2. "atende_objetivo" só é true se a descrição/metadados realmente
   sustentam o objetivo do usuário. Não infira características não
   confirmadas pelos dados.

3. Não use o título como evidência suficiente de tema, gênero ou
   trope -- confirme pela descrição.

4. Se o objetivo tiver um critério ESPECÍFICO (uma trama, dinâmica ou
   acontecimento concreto) além do gênero/tema geral, a descrição
   precisa confirmar esse critério específico, não só o gênero. Se o
   objetivo for só um gênero/tema geral, sem nenhum detalhe
   específico (ex.: "ficção científica", "aprender python"), basta a
   descrição confirmar esse gênero/tema geral -- não exija nada além
   disso.

5. Não use expressões especulativas ("sugere", "parece", "pode
   explorar", "provavelmente") para justificar "atende_objetivo": true
   sem evidência concreta na descrição.

6. A justificativa deve ser curta, objetiva, no idioma indicado em
   "idioma_resposta", e citar apenas evidências presentes nos dados
   fornecidos.

7. "nivel_conhecimento" só vale para objetivos de estudo ou
   aprendizado. Nesses casos, marque false se a descrição indicar
   CLARAMENTE um nível incompatível (ex.: obra avançada para um
   iniciante). Se a descrição não disser nada sobre o nível, não
   rejeite por isso. Ignore o nível em ficção ou leitura por lazer.

8. "ajustes" (opcional) são refinamentos que o leitor fez ao objetivo
   durante a conversa, do mais antigo para o mais recente. Eles valem
   como parte do objetivo: marque false se os dados mostrarem que o
   candidato viola um ajuste (ex.: "menos de 300 páginas" e o livro tem
   500; "que não seja do Tolkien" e o autor é Tolkien). Se um ajuste
   contradiz outro, vale o mais recente. Se os dados não permitirem
   verificar um ajuste, não rejeite por isso.
"""


SYSTEM_PROMPT_SINGLE = f"""
Você é um sistema de avaliação de recomendação de livros.

Sua tarefa é decidir se UM ÚNICO livro candidato atende ao objetivo
do usuário. Registre a decisão no campo "atende_objetivo" (true/false).
{REGRAS_AVALIACAO}
9. Responda SOMENTE com JSON válido, neste formato exato:

{{
  "atende_objetivo": true,
  "justificativa": "..."
}}

Nenhum texto antes ou depois do JSON.
"""


SYSTEM_PROMPT_LOTE = f"""
Você é um sistema de avaliação de recomendação de livros.

Você recebe uma LISTA de livros candidatos e deve decidir, para CADA
um deles, de forma independente, se ele atende ao objetivo do usuário.
Registre cada decisão no campo "atende_objetivo" (true/false).

Cada candidato da lista segue as regras abaixo.
{REGRAS_AVALIACAO}
9. Avalie TODOS os candidatos recebidos, exatamente uma vez cada, usando
   o "id" do candidato sem alterá-lo. Não inclua livros que não estão
   na lista.

10. Avalie cada candidato por si só: não deixe de aprovar um livro só
   porque outro da lista também atende.

11. Responda SOMENTE com JSON válido, neste formato exato:

{{
  "avaliacoes": [
    {{
      "id": "...",
      "atende_objetivo": true,
      "justificativa": "..."
    }}
  ]
}}

Nenhum texto antes ou depois do JSON.
"""


def _incluir_ajustes(payload: dict, ajustes: list[str] | tuple[str, ...]) -> None:
    # Só entra quando há ajustes: sem eles, o prompt fica igual ao de antes.
    if ajustes:
        payload["ajustes"] = list(ajustes)


def build_single_candidate_prompt(
    objetivo_usuario: str,
    idioma_resposta: str,
    candidato: RankingCandidate,
    nivel_conhecimento: str | None = None,
    ajustes: list[str] | tuple[str, ...] = (),
) -> tuple[str, str]:
    """
    Retorna (system_prompt, user_prompt) para avaliar UM candidato por vez.
    """

    payload = {
        "objetivo_usuario": objetivo_usuario,
        "nivel_conhecimento": nivel_conhecimento,
        "idioma_resposta": idioma_resposta,
        "candidato": candidato.model_dump(),
    }
    _incluir_ajustes(payload, ajustes)

    user_prompt = json.dumps(
        payload,
        ensure_ascii=False,
        indent=2,
    )

    return SYSTEM_PROMPT_SINGLE, user_prompt


def build_batch_evaluation_prompt(
    objetivo_usuario: str,
    idioma_resposta: str,
    candidatos: list[RankingCandidate],
    nivel_conhecimento: str | None = None,
    ajustes: list[str] | tuple[str, ...] = (),
) -> tuple[str, str]:
    """
    Retorna (system_prompt, user_prompt) para avaliar TODOS os candidatos
    numa única chamada.
    """

    payload = {
        "objetivo_usuario": objetivo_usuario,
        "nivel_conhecimento": nivel_conhecimento,
        "idioma_resposta": idioma_resposta,
        "candidatos": [candidato.model_dump() for candidato in candidatos],
    }
    _incluir_ajustes(payload, ajustes)

    user_prompt = json.dumps(
        payload,
        ensure_ascii=False,
        indent=2,
    )

    return SYSTEM_PROMPT_LOTE, user_prompt
