# Book Recommender

Sistema de recomendação de leitura que utiliza um LLM para descoberta semântica de candidatos e o Google Books para validação de existência e metadados. A aplicação possui uma interface conversacional em React para coletar objetivos e preferências de leitura.

O sistema descobre e valida sugestões de livros, combinando um
LLM (descoberta semântica) com o catálogo do Google Books, com um fallback por palavras-chave quando a descoberta semântica não retorna nada.

Monorepo com duas partes:

```
book-recommender/
  backend/    # API REST (FastAPI + SQLAlchemy)
  frontend/   # SPA em React (Vite) — interface conversacional para o recomendador
```

## Como funciona, em resumo

1. O usuário se cadastra/loga (`/api/v1/auth`).
2. Conta um **objetivo de leitura** (ex.: "aprender python", "ler um romance
   envolvente") e, opcionalmente, o **nível de conhecimento** no assunto.
3. Pode adicionar **preferências de gênero** (peso por gênero) para refinar
   os resultados.
4. O backend utiliza o contexto do usuário para **descobrir candidatos** semanticamente via LLM. Os candidatos são então **validados** contra
   o Google Books (existe? dados batem?) e
   **ranqueados** por regras determinísticas (`POST /api/v1/recommendations/`).
   As etapas são orquestradas como um grafo LangGraph
   (`services/recommendation_graph.py`), e `POST /api/v1/recommendations/stream`
   transmite o progresso de cada uma (Server-Sent Events) para o chat.
   Cada rodada é salva (`GET /api/v1/recommendations/historico`), e livros
   já recomendados para o mesmo objetivo não se repetem.
5. Cada livro recomendado recebe **feedback** ("me interessa", "não é pra
   mim", "já li" — `PATCH /api/v1/recommendations/itens/{id}`), que entra
   no perfil usado nas próximas descobertas.
6. A conversa tem **memória**: com um objetivo em andamento, cada nova
   mensagem é classificada pelo agente como **ajuste** desse objetivo
   ("mais curto", "sem ser do Tolkien", "gostei do segundo") ou como
   **pedido novo**. Ajustes são reescritos de forma autossuficiente (o
   agente resolve "o segundo" pelo título da última rodada e "mais curto"
   por um número de páginas), salvos em `/api/v1/goals/{id}/ajustes` e
   considerados na descoberta e na avaliação das próximas rodadas.
7. Livros aceitos podem ser marcados no **histórico de leitura**
   (`/api/v1/reading-history`), com status (lendo, lido, etc.).

No frontend, o fluxo de recomendação é apresentado por meio de uma interface conversacional (ver seção [Frontend](#frontend) abaixo). A API permanece REST e recebe operações estruturadas, como criação de objetivos e preferências. O LLM é utilizado no backend para interpretar as mensagens (`POST /api/v1/intent/interpret`), para a descoberta semântica dos livros e para avaliar os candidatos.

## Backend

**Stack:** FastAPI, SQLAlchemy (ORM), Pydantic (schemas de entrada/saída),
`uv` como gerenciador de pacotes/ambiente, `ruff` para lint.

### Estrutura (`backend/api/`)

```
api/
  database/                 # engine, Base, sessão
  models/                   # User, UserGoal, UserPreference, ReadingHistory
  schemas/                  # contratos Pydantic (request/response)
  domain/
    scoring.py               # ranqueamento dos candidatos
  filters/
    candidate_filter.py      # filtragem de candidatos do LLM
  infrastructure/
    llm/                     # prompts de descoberta, validação da saída do LLM
    google_books/            # client, query builder, validação de metadados
  services/
    recommendation_graph.py    # grafo LangGraph: etapas, desvios e estado
    recommendation_service.py  # etapas do grafo, contexto do leitor e persistência
  routers/                  # auth, goals, preferences, recommendations, reading-history
main.py                     # app FastAPI, CORS, registro de routers
```

### Rodando localmente

> Confirme estes comandos contra o `pyproject.toml` / scripts do projeto —
> assumindo o padrão `uv` + `uvicorn`:

```bash
docker compose up -d postgres
cd backend
uv sync
cp .env.example .env   # preencha as chaves necessárias (ver abaixo)
uv run uvicorn main:app --reload
```

API disponível em `http://localhost:8000` (docs interativos em
`http://localhost:8000/docs`).

### Variáveis de ambiente

Ver `backend/.env.example` para a lista completa. Em linhas gerais, espere
precisar configurar:
- Conexão com o banco de dados
- LLM: por padrão o Gemini (`LLM_PROVIDER=gemini`, `GEMINI_API_KEY`,
  `GEMINI_MODEL`); para rodar com modelo local, `LLM_PROVIDER=ollama` +
  `OLLAMA_BASE_URL`/`OLLAMA_MODEL` e `LLM_AVALIACAO_EM_LOTE=false`
- Chave de API do Google Books (se exigida pelo endpoint usado)
- Segredo/algoritmo de JWT para autenticação

### CORS

O frontend roda em `http://localhost:5173` por padrão. Confirme em
`backend/main.py` que essa origem está liberada no `CORSMiddleware` antes
de subir os dois juntos.

### Lint

```bash
cd backend
uv run ruff check .          # lint
uv run ruff check . --fix    # corrige o que for automático (ex.: ordenação de imports)
```

O CI roda `uv run ruff check .` — rode localmente antes de commitar para
evitar quebra de pipeline.

## Frontend

**Stack:** React 18 + Vite, `react-router-dom` para rotas, TanStack Query
para os dados da API, CSS Modules com design tokens (sem framework de CSS),
ícones do `lucide-react`, ESLint e Vitest.

### Rodando localmente

```bash
cd frontend
npm install
cp .env.example .env   # ajuste VITE_API_URL se a API não estiver em localhost:8000
npm run dev
```

Abre em `http://localhost:5173`.

### Estrutura

```
src/
  api/
    client.js             # fetch + autenticação (Bearer) + leitura do stream SSE
    queries.js            # TanStack Query: chaves de cache, queries e mutações
  context/                # sessão (login/registro/logout; limpa o cache ao trocar de conta)
  hooks/
    useRecommendationChat # fluxo da conversa: objetivo, ajuste, gênero, busca, feedback
    useThread             # mensagens da conversa (useReducer)
  components/
    Layout, BookCard, Loader, EmptyState, ProtectedRoute
    chat/                 # ChatMessage (uma por tipo), MessageBubble, ChatComposer
  pages/
    LoginPage / RegisterPage
    RecommendationsPage   # "Conversa" — tela principal, só renderiza o hook
    GoalsPage             # "Meus pedidos" — objetivos já pedidos
    PreferencesPage       # pesos por gênero
    HistoryPage           # status de leitura dos livros marcados
  lib/                    # funções puras (links, capas, texto do pipeline)
  styles/
    tokens.css            # design tokens (cores, fontes, espaçamentos)
    base.css              # reset, tipografia e primitivos globais (.btn, .field…)
```

Cada componente e página tem o próprio `*.module.css` (CSS Modules). Os
testes (`*.test.js[x]`) ficam ao lado do código.

### Scripts

```bash
npm run dev      # servidor de desenvolvimento
npm run lint     # ESLint
npm test         # Vitest + Testing Library
npm run build    # build de produção
```

A CI (`.github/workflows/frontend-ci.yml`) roda lint, testes e build a cada
push que mexe no frontend.

### Como funciona a interface conversacional

A tela principal utiliza uma interface conversacional para transformar a interação com o sistema de recomendação em uma sequência de mensagens. A conversa, porém, não é conduzida por um agente de IA: as ações disponíveis são determinadas pela interface e convertidas em chamadas à API REST.

O texto digitado pode ser enviado em dois modos:
- **Objetivo** (padrão): cria um novo objetivo de leitura e solicita
  recomendações. Se já houver um objetivo em andamento, o agente pode
  tratar a mensagem como um ajuste dele; a resposta mostra o ajuste
  entendido, com o botão "Não, é um pedido novo" para desfazê-lo e criar
  um objetivo com o texto como foi digitado.
- **Gênero**: cria uma preferência de gênero e refaz a busca considerando
  o gênero atual.

Objetivos antigos ficam disponíveis em **Meus pedidos**, de onde dá para
retomar qualquer um deles ("Retomar e buscar recomendações"), reativando-o
e disparando a busca na hora. Só um objetivo fica ativo por vez, e quem garante isso é o
backend: criar um objetivo ou chamar `POST /api/v1/goals/{id}/ativar`
desativa os demais.

Ao reabrir a conversa, ela mostra a última rodada do objetivo ativo. Uma
busca em andamento pode ser cancelada ("Cancelar busca").

### Design

Paleta de papel e capa de livro (verde pano de encadernação, dourado de
folha de rosto), tipografia Fraunces (display) + Inter (corpo) + IBM Plex
Mono (dados: scores, ids, datas). Tokens centralizados em `src/styles/tokens.css`.

Livros sem capa no Google Books ganham uma capa de pano gerada
(`BookCover`), com a cor escolhida de forma estável pelo título. A marca
(três livros numa prateleira) está em `components/Logo.jsx` e em
`public/favicon.svg`. O layout se adapta a telas estreitas (a partir de
~760px a navegação vira uma linha rolável).

## Qualidade do recomendador

Medimos métricas objetivas (completude, taxa de fallback, latência, taxa de
recomendações com status "incerto") rodando o pipeline real contra um
conjunto pequeno de objetivos de exemplo. **Isto não é um benchmark com
gabarito de livros esperados** — validar se as recomendações são de fato
boas (relevância de conteúdo) é o Grupo 2, ainda não implementado; o que
temos hoje mede comportamento do pipeline (falha, completa, é rápido?),
não qualidade editorial.

### Modelo de linguagem

O LLM padrão é o Gemini (`gemini-3.5-flash-lite`, via API do Google), com
saída estruturada (schema Pydantic) e avaliação dos candidatos **em lote**
— uma única chamada para todos, em vez de uma por candidato.

O projeto também roda com um modelo local via Ollama (`LLM_PROVIDER=ollama`).
A linha de base mais abaixo foi medida nesse modo, com `llama3.2:3b` em
hardware sem GPU dedicada: modelo menor = mais falhas de reranking, mais
fallback pra score determinístico e mais recomendações com status
"incerto". Com modelos pequenos, use `LLM_AVALIACAO_EM_LOTE=false` (uma
chamada por candidato), que eles seguem com mais consistência.

### Última medição

[evals/results/group1_2026-12-15.md](backend/evals/results/group1_2026-12-15.md)
— commit `3ef46ac`, Gemini `gemini-3.5-flash-lite` (avaliação em lote),
**n=5 execuções por objetivo** (8 objetivos, 40 execuções).

| Métrica | Valor |
|---|---|
| Completude média | 69.2% (77.1% sem a entrada de ruído) |
| Taxa de fallback | 0.0% |
| Uso do pipeline legado | 28.2% |
| Recomendações "incerto" | 21.0% (17/81) |
| Tempo p50 / p95 | 10.7s / 17.0s |
| Tokens médios por execução (entrada / saída) | 3588 / 799 |

Como ler esses números:

- A entrada de ruído proposital (`xn7q##…`) deve mesmo terminar sem
  recomendações: ela puxa a completude média para baixo, e a única
  execução com erro (1/40) foi ela, respondendo "nenhum livro encontrado".
- Os pontos fracos estão em objetivos amplos ou de nicho: "ler um romance
  envolvente" caiu no pipeline legado em 3 de 5 execuções (duas sem nenhuma
  recomendação), e "biografia de um cientista" preencheu de 1 a 2 das 3
  vagas. "Entender economia comportamental" completa, mas com muitos livros
  "incerto" (9/14).

### Medições anteriores

| Medição | Modelo | n por objetivo | Completude | Fallback | "Incerto" | p50 / p95 |
|---|---|---|---|---|---|---|
| [2026-09-10](backend/evals/results/group1_2026-09-10.md) | `llama3.2:3b` (local) | 1 | 79.2% | 25.0% | 21.1% | 38s / 49s |
| [2026-12-14](backend/evals/results/group1_2026-12-14.md) | `gemini-3.5-flash-lite` | 1 | 87.5% | 25.0% | 9.5% | 19.1s / 26.0s |

⚠️ Com n=1 por objetivo, cada medição anterior é só um retrato pontual (o
LLM não é determinístico): a diferença para a medição com n=5 mostra
justamente isso. Compare execuções com `--runs 5` ou mais antes de tomar
decisões com base nesses números.

### Como rodar

```bash
cd backend
POSTGRES_DB=books_eval uv run python -m evals.run_group1_metrics --runs 5 --eu-sei-que-isso-usa-o-banco-configurado
```

Aponte `POSTGRES_DB` (e demais variáveis de `api/core/config.py`) para um
banco de teste, não o de desenvolvimento — o script cria e apaga um
usuário fake por execução. Ver o docstring do script para detalhes de
custo/tokens e das ressalvas de cada métrica.

## Limitações conhecidas

- O modo do composer (objetivo ou gênero) ainda define o tipo da
  entrada; o agente só decide entre ajuste e pedido novo dentro do modo
  objetivo.
- Não há checagem de duplicidade de objetivo nem validação do que é
  digitado como "gênero" (aceita qualquer texto).
- Ajustes que o Google Books não permite verificar (ex.: páginas
  ausentes no registro) não reprovam o livro: a avaliação só rejeita
  quando os dados mostram que o ajuste foi violado.

## Próximos passos possíveis

- Validação/normalização de gênero (lista conhecida + confirmação para
  texto fora do padrão).
- Deixar o agente decidir também entre objetivo e gênero, dispensando o
  seletor de modo do composer.