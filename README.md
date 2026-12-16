# Book Recommender

Recomendador de leitura conversacional. A pessoa conta o que quer ler em
linguagem natural e um agente sugere livros: um LLM (Gemini) **descobre**
candidatos, o Google Books **confirma** que eles existem e regras
determinísticas **ranqueiam** o resultado.

![Pedido de livros seguido do ajuste "indique um mais curto", reescrito pelo agente antes da nova busca](docs/images/ajuste-conversa.gif)

| Ajuste na conversa | Meus pedidos | Celular |
|---|---|---|
| ![Mensagem tratada como ajuste do pedido](docs/images/ajuste.png) | ![Lista de objetivos de leitura](docs/images/meus-pedidos.png) | ![Conversa numa tela estreita](docs/images/mobile-conversa.png) |

> As capturas usam dados de exemplo.

**Stack:** FastAPI · SQLAlchemy · Alembic · PostgreSQL · LangGraph · Gemini
(ou Ollama) · Google Books API · React 18 · Vite · TanStack Query · CSS Modules

## Sumário

- [Arquitetura](#arquitetura)
- [Pipeline de recomendação](#pipeline-de-recomendação)
- [Conversa com memória](#conversa-com-memória)
- [Modelo de dados](#modelo-de-dados)
- [Rodando localmente](#rodando-localmente)
- [Qualidade do recomendador (evals)](#qualidade-do-recomendador-evals)
- [Limitações e próximos passos](#limitações-e-próximos-passos)

## Arquitetura

```mermaid
flowchart LR
    subgraph FE["Frontend · React + Vite"]
        UI["Páginas<br/>Conversa · Meus pedidos<br/>Preferências · Histórico"]
        Hook["useRecommendationChat"]
        Q["TanStack Query<br/>(cache da API)"]
    end

    subgraph BE["Backend · FastAPI"]
        R["routers<br/>auth · goals · preferences<br/>intent · recommendations<br/>reading-history"]
        S["services<br/>intenção + grafo LangGraph"]
        D["domain<br/>score determinístico"]
        I["infrastructure<br/>clientes LLM e Google Books"]
    end

    DB[("PostgreSQL")]
    LLM["Gemini<br/>(ou Ollama local)"]
    GB["Google Books API"]

    UI --> Hook --> Q
    Q -- "REST (JWT)" --> R
    Hook -- "SSE: progresso" --> R
    R --> S
    S --> D
    S --> I
    I --> LLM
    I --> GB
    S --> DB
```

Cada camada do backend tem um papel:

| Camada | Papel |
|---|---|
| `routers` + `schemas` | HTTP, autenticação JWT e contratos Pydantic de entrada e saída |
| `services` | Regras de negócio e orquestração do pipeline (`recommendation_graph.py`) |
| `domain` | Score dos candidatos, sem I/O nem LLM, fácil de testar |
| `infrastructure` | Clientes do LLM (prompts, saída estruturada) e do Google Books |
| `models` + Alembic | Tabelas e migrations versionadas |

## Pipeline de recomendação

As etapas são nós de um grafo LangGraph. Quando uma etapa falha, o grafo
desvia para um plano B em vez de devolver erro:

```mermaid
flowchart LR
    START(( )) --> descobrir
    descobrir -- "candidatos" --> validar
    descobrir -- "LLM falhou" --> legado
    validar -- "sobrou algum" --> pontuar
    validar -- "nenhum confirmado" --> legado
    legado["buscar_legado<br/>(palavras-chave)"] --> pontuar
    pontuar --> avaliar
    avaliar -- "aprovado" --> FIM(( ))
    avaliar -- "LLM falhou" --> fallback["fallback_score"] --> FIM
    avaliar -. "rejeitou tudo<br/>(só vindo da descoberta)" .-> legado
```

| Etapa | O que faz | Usa LLM? |
|---|---|---|
| **descobrir** | Sugere candidatos (título, autor, gêneros) a partir do objetivo, do perfil e dos ajustes, com saída estruturada | Sim |
| **validar** | Procura cada candidato no Google Books e compara título e autor por similaridade. Tira o que já foi lido ou recomendado | Não |
| **buscar_legado** | Plano B da busca: palavras-chave no Google Books | Só para gerar as palavras |
| **pontuar** | Score determinístico: idioma, gêneros preferidos (com peso) e avaliações | Não |
| **avaliar** | Lê as descrições dos mais bem pontuados, escolhe 3 e justifica (uma única chamada para todos) | Sim |
| **fallback_score** | Plano B da avaliação: usa os 3 de maior score | Não |

A validação decide se o livro pode ser mostrado:

```mermaid
flowchart LR
    C["Candidato do LLM"] --> B{"Melhor resultado<br/>no Google Books"}
    B -- "título ≥ 0,82 e autor ≥ 0,65" --> V["validado"]
    B -- "título ≥ 0,5" --> U["incerto<br/>(aparece como 'a confirmar')"]
    B -- "abaixo disso" --> X["descartado"]
```

Cada etapa emite um aviso de progresso, que
`POST /api/v1/recommendations/stream` envia ao chat por Server-Sent Events.
Cada rodada é salva, e livros já recomendados para o mesmo objetivo não se
repetem.

## Conversa com memória

Com um objetivo em andamento, o agente decide se a mensagem **ajusta** o
pedido atual ou abre um **pedido novo**:

```mermaid
sequenceDiagram
    actor U as Leitor
    participant F as Frontend
    participant API as FastAPI
    participant LLM as Gemini

    U->>F: "algo mais curto, até 300 páginas"
    F->>API: POST /intent/interpret
    API->>LLM: classificar com o contexto da última rodada
    LLM-->>API: ajuste: "livros com no máximo 300 páginas"
    API-->>F: tipo = ajuste
    F->>API: POST /goals/{id}/ajustes
    F->>API: POST /recommendations/stream
    loop cada etapa do grafo
        API-->>F: event: progresso
    end
    API-->>F: event: resultado (3 livros)
    F-->>U: ajuste entendido + livros<br/>("Não, é um pedido novo" desfaz)
```

O ajuste é reescrito de forma autossuficiente ("gostei do segundo" vira o
título do livro; "mais curto" vira um número de páginas), fica salvo e
entra na descoberta e na avaliação das rodadas seguintes.

O feedback em cada livro ("me interessa", "não é pra mim", "já li") e o
histórico de leitura também entram no perfil das próximas buscas.

## Modelo de dados

```mermaid
erDiagram
    users ||--o{ user_goals : tem
    users ||--o{ user_preferences : tem
    users ||--o{ reading_history : tem
    user_goals ||--o{ goal_refinements : "ajustes"
    user_goals ||--o{ recommendation_runs : "rodadas"
    recommendation_runs ||--|{ recommended_items : contém

    users {
        int id
        string email
        string idioma_preferido
    }
    user_goals {
        int id
        string objetivo
        enum nivel_conhecimento
        bool ativo "só um ativo por usuário"
    }
    user_preferences {
        string genero
        float peso "0 a 1"
    }
    goal_refinements {
        string texto_original
        string ajuste
    }
    recommendation_runs {
        string pipeline "descoberta ou legado"
        bool fallback_usado
        json ajustes
    }
    recommended_items {
        string book_id
        int posicao
        float score_deterministico
        string status_validacao
        enum feedback
    }
    reading_history {
        string book_id "único por usuário"
        enum status
        enum feedback
    }
```

## Rodando localmente

```bash
# banco
docker compose up -d postgres

# backend: http://localhost:8000 (docs em /docs)
cd backend
uv sync
cp .env.example .env          # GEMINI_API_KEY, GOOGLE_BOOKS_API_KEY, SECRET_KEY…
uv run alembic upgrade head
uv run uvicorn main:app --reload

# frontend: http://localhost:5173
cd frontend
npm install
cp .env.example .env          # VITE_API_URL, se a API não estiver em localhost:8000
npm run dev
```

Para usar um modelo local em vez do Gemini, configure `LLM_PROVIDER=ollama`,
`OLLAMA_BASE_URL` e `OLLAMA_MODEL`. Com modelos pequenos, use também
`LLM_AVALIACAO_EM_LOTE=false`.

| | Backend | Frontend |
|---|---|---|
| Lint | `uv run ruff check .` | `npm run lint` |
| Testes | `uv run pytest` (precisa de um Postgres de teste: apaga as tabelas) | `npm test` |
| Build | — | `npm run build` |

A CI roda o ruff no backend e lint, testes e build no frontend
(`.github/workflows/frontend-ci.yml`). Detalhes do frontend estão em
[frontend/README.md](frontend/README.md).

## Qualidade do recomendador (evals)

Um script roda o pipeline real (Gemini + Google Books) em 8 objetivos de
exemplo, incluindo uma entrada de ruído proposital. Ele mede o
**comportamento** do pipeline, não se os livros são bons: não há gabarito
de livros esperados.

**Última medição:** [2026-12-15](backend/evals/results/group1_2026-12-15.md),
commit `3ef46ac`, `gemini-3.5-flash-lite`, 5 execuções por objetivo (40 no
total).

| Métrica | Valor |
|---|---|
| Completude (vagas de recomendação preenchidas) | 69,2% (77,1% sem a entrada de ruído) |
| Fallback na avaliação | 0% |
| Uso do pipeline legado | 28,2% |
| Livros com validação "incerto" | 21,0% (17/81) |
| Tempo p50 / p95 | 10,7 s / 17,0 s |
| Tokens por execução (entrada / saída) | 3588 / 799 |

```mermaid
xychart-beta
    title "Tempo mediano por busca (s)"
    x-axis ["llama3.2:3b local (n=1)", "Gemini (n=1)", "Gemini (n=5)"]
    y-axis "segundos" 0 --> 40
    bar [38, 19.1, 10.7]
```

- A entrada de ruído deve terminar sem recomendações: ela baixa a
  completude média e foi a única execução com erro (1/40, "nenhum livro
  encontrado").
- Pontos fracos: "ler um romance envolvente" caiu no legado em 3 de 5
  execuções (duas vazias), "biografia de um cientista" preencheu 1 ou 2
  das 3 vagas, e "entender economia comportamental" teve muitos livros
  "incerto" (9/14).

<details>
<summary>Medições anteriores</summary>

| Medição | Modelo | n por objetivo | Completude | Fallback | "Incerto" | p50 / p95 |
|---|---|---|---|---|---|---|
| [2026-09-10](backend/evals/results/group1_2026-09-10.md) | `llama3.2:3b` (local) | 1 | 79,2% | 25,0% | 21,1% | 38 s / 49 s |
| [2026-12-14](backend/evals/results/group1_2026-12-14.md) | `gemini-3.5-flash-lite` | 1 | 87,5% | 25,0% | 9,5% | 19,1 s / 26,0 s |

Com uma execução por objetivo, cada uma é só um retrato pontual: o LLM não
é determinístico, e a diferença para a medição com n=5 mostra isso.

</details>

Para rodar (o script cria e apaga um usuário de teste, então use um banco
separado):

```bash
cd backend
POSTGRES_DB=books_eval uv run alembic upgrade head
POSTGRES_DB=books_eval uv run python -m evals.run_group1_metrics --runs 5 --eu-sei-que-isso-usa-o-banco-configurado
```

## Limitações e próximos passos

- O composer ainda pede para escolher entre objetivo e gênero; o agente só
  decide entre ajuste e pedido novo. Próximo passo: deixar o agente
  decidir também isso.
- O texto digitado como gênero não é validado nem normalizado.
- Ajustes que o Google Books não permite verificar (ex.: livro sem número
  de páginas) não reprovam o livro.
- Os evals medem o pipeline, não a relevância das recomendações.
