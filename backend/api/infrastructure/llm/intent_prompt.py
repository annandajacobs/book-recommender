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


SYSTEM_PROMPT_CONVERSA = """
Você acompanha uma conversa em que um leitor pede recomendações de
livros. Ele já tem um OBJETIVO de leitura em andamento e, possivelmente,
já recebeu recomendações. Agora mandou uma nova mensagem. Decida se ela
AJUSTA o pedido atual ou se é um pedido NOVO, e extraia os dados em JSON.

DADOS RECEBIDOS:
- "objetivo_atual": o pedido em andamento.
- "ajustes_anteriores": refinamentos que o leitor já fez, do mais antigo
  para o mais recente.
- "ultimas_recomendacoes": os livros da última rodada, na ordem em que
  foram mostrados (posicao 1 = o primeiro), com páginas quando conhecidas.
- "mensagem": o que o leitor acabou de escrever.

CAMPOS:

1. "tipo":
   - "ajuste" quando a mensagem refina, restringe ou corrige o pedido atual
     ou reage às recomendações ("mais curto", "sem ser do Tolkien", "algo
     mais leve", "gostei do segundo, quero mais assim", "em português").
   - "novo_objetivo" quando a mensagem muda de assunto e não depende do
     pedido atual ("agora quero aprender a cozinhar").
   - Na dúvida, prefira "ajuste" se a mensagem só faz sentido junto do
     pedido atual; caso contrário, "novo_objetivo".

2. "ajuste" (só quando tipo = "ajuste"; senão null): a instrução reescrita
   de forma AUTOSSUFICIENTE, no idioma do leitor, com no máximo 200
   caracteres, para quem não viu a conversa.
   - Resolva referências usando "ultimas_recomendacoes": "o segundo" vira
     o título e autor do livro na posicao 2; "esse aí", "o primeiro" etc.
   - Torne comparações concretas quando houver dados: "mais curto" vira
     "com menos de N páginas", usando as páginas das últimas
     recomendações; sem páginas conhecidas, use "mais curto que os
     sugeridos antes".
   - Não repita o objetivo atual nem os ajustes anteriores: escreva só a
     novidade.
   - Não acrescente nada que o leitor não disse.

3. "objetivo" (só quando tipo = "novo_objetivo"; senão null): o novo
   pedido como objetivo de leitura curto e autossuficiente, com no máximo
   200 caracteres. Remova só o enchimento ("oi", "quero", "me recomenda")
   e PRESERVE todo detalhe específico.

4. "nivel_conhecimento" (só quando tipo = "novo_objetivo"; senão null):
   "iniciante", "intermediario" ou "avancado", SOMENTE se o leitor
   declarar o próprio nível. Sem indício claro, null.

Responda SOMENTE com JSON válido, sem texto antes ou depois.

EXEMPLOS:

Entrada: {"objetivo_atual": "fantasia épica", "ultimas_recomendacoes": [{"posicao": 1, "titulo": "O Nome do Vento", "autor": "Patrick Rothfuss", "paginas": 656}, {"posicao": 2, "titulo": "O Hobbit", "autor": "J. R. R. Tolkien", "paginas": 336}], "mensagem": "gostei do segundo, mas quero algo mais curto"}
Saída: {"tipo": "ajuste", "ajuste": "na linha de O Hobbit (J. R. R. Tolkien), com menos de 336 páginas", "objetivo": null, "nivel_conhecimento": null}

Entrada: {"objetivo_atual": "fantasia épica", "mensagem": "nada do Tolkien, por favor"}
Saída: {"tipo": "ajuste", "ajuste": "que não seja de J. R. R. Tolkien", "objetivo": null, "nivel_conhecimento": null}

Entrada: {"objetivo_atual": "fantasia épica", "mensagem": "agora quero aprender python do zero"}
Saída: {"tipo": "novo_objetivo", "ajuste": null, "objetivo": "aprender Python do zero", "nivel_conhecimento": "iniciante"}
"""


def build_conversation_intent_prompt(texto: str, conversa: dict) -> tuple[str, str]:
    """
    (system_prompt, user_prompt) para classificar uma mensagem enviada com
    um objetivo em andamento. `conversa` traz objetivo_atual e, se houver,
    ajustes_anteriores e ultimas_recomendacoes.
    """
    payload = {campo: valor for campo, valor in conversa.items() if valor not in (None, [])}
    payload["mensagem"] = texto
    user_prompt = json.dumps(payload, ensure_ascii=False, indent=2)
    return SYSTEM_PROMPT_CONVERSA, user_prompt


def build_goal_intent_prompt(texto: str) -> tuple[str, str]:
    """(system_prompt, user_prompt) para interpretar um OBJETIVO de leitura."""
    user_prompt = json.dumps({"texto": texto}, ensure_ascii=False)
    return SYSTEM_PROMPT_OBJETIVO, user_prompt


def build_genre_intent_prompt(texto: str) -> tuple[str, str]:
    """(system_prompt, user_prompt) para interpretar PREFERÊNCIAS DE GÊNERO."""
    user_prompt = json.dumps({"texto": texto}, ensure_ascii=False)
    return SYSTEM_PROMPT_GENERO, user_prompt