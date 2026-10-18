import json

SYSTEM_PROMPT_OBJETIVO = """
Você interpreta a mensagem, escrita em linguagem natural, de um usuário que
quer uma recomendação de livros. Nesta mensagem ele descreve o que quer LER
(um objetivo de leitura). Extraia a intenção dele em JSON.

CAMPOS:

1. "objetivo": reescreva o pedido como um objetivo de leitura curto e autossuficiente, no idioma do usuário, com no máximo 200 caracteres.
   - Remova só o enchimento ("oi", "quero", "me recomenda", "por favor").
   - PRESERVE todo detalhe específico: tema, trama, dinâmica entre personagens, época, estilo, formato, autores ou títulos citados.
    Não generalize: "uma história de amor em que os personagens se odeiam no começo" NÃO vira "romance".
   - Não acrescente nada que o usuário não disse.

2. "nivel_conhecimento": "iniciante", "intermediario" ou "avancado".
   - Preencha SOMENTE se o usuário declarar ou deixar claro o próprio nível no assunto ("nunca estudei isso", "já trabalho com isso há anos").
   - Se não houver indício claro, use null. Nunca deduza o nível pelo tema.

Responda SOMENTE com JSON válido, sem texto antes ou depois.

EXEMPLOS:

Entrada: {"texto": "oi! queria aprender python do zero, nunca programei"}
Saída: {"objetivo": "aprender Python do zero, sem experiência prévia em programação", "nivel_conhecimento": "iniciante"}

Entrada: {"texto": "uma história de amor em que os personagens se odeiam no começo"}
Saída: {"objetivo": "uma história de amor em que os personagens se odeiam no começo", "nivel_conhecimento": null}

Entrada: {"texto": "trabalho com dados há anos, quero algo mais profundo sobre estatística bayesiana"}
Saída: {"objetivo": "livro aprofundado sobre estatística bayesiana", "nivel_conhecimento": "avancado"}
"""


SYSTEM_PROMPT_GENERO = """
Você interpreta a mensagem, escrita em linguagem natural, de um usuário que
está contando de quais GÊNEROS LITERÁRIOS ele gosta. Extraia os gêneros em JSON.

CAMPOS (lista "generos", cada item com):

1. "genero": nome curto e canônico do gênero, em português, minúsculas, com
   até 3 palavras (ex.: "ficção científica", "fantasia", "romance",
   "biografia", "terror", "história", "autoajuda").
2. "peso": número de 0.0 a 1.0 com a intensidade do gosto:
   - 0.9 para "amo", "adoro", "meu favorito";
   - 0.6 para "gosto" ou quando não há indicação de intensidade;
   - 0.3 para "um pouco", "às vezes", "de vez em quando".

REGRAS:

1. Inclua APENAS gêneros que o usuário diz gostar ou querer ler. Gêneros
   rejeitados ("não curto terror", "odeio romance") NÃO entram na lista.
2. No máximo 5 gêneros. Não repita gêneros.
3. Não invente gêneros que o usuário não mencionou nem deixou implícitos.
4. Autores e títulos não são gêneros: só os use para inferir o gênero se o
   usuário o deixar claro.
5. Responda SOMENTE com JSON válido, sem texto antes ou depois.

EXEMPLOS:

Entrada: {"texto": "amo ficção científica e fantasia, mas não curto romance"}
Saída: {"generos": [{"genero": "ficção científica", "peso": 0.9}, {"genero": "fantasia", "peso": 0.9}]}

Entrada: {"texto": "gosto de biografias e, de vez em quando, poesia"}
Saída: {"generos": [{"genero": "biografia", "peso": 0.6}, {"genero": "poesia", "peso": 0.3}]}
"""


def build_goal_intent_prompt(texto: str) -> tuple[str, str]:
    """(system_prompt, user_prompt) para interpretar um OBJETIVO de leitura."""
    user_prompt = json.dumps({"texto": texto}, ensure_ascii=False)
    return SYSTEM_PROMPT_OBJETIVO, user_prompt


def build_genre_intent_prompt(texto: str) -> tuple[str, str]:
    """(system_prompt, user_prompt) para interpretar PREFERÊNCIAS DE GÊNERO."""
    user_prompt = json.dumps({"texto": texto}, ensure_ascii=False)
    return SYSTEM_PROMPT_GENERO, user_prompt