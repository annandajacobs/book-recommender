# Estante — frontend

Interface web para o Book Recommender: login/cadastro, objetivos de leitura,
preferências de gênero, recomendações e histórico de leitura.

## Rodando localmente

```bash
npm install
cp .env.example .env   # ajuste VITE_API_URL se a API não estiver em localhost:8000
npm run dev
```

Abre em `http://localhost:5173`.

## Pré-requisito no backend

O backend precisa aceitar requisições vindas de `http://localhost:5173` via
CORS. Confirme em `backend/main.py` que `CORSMiddleware` está registrado com
essa origem antes de subir a API (`uvicorn main:app --reload`).

## Estrutura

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

## Scripts

```bash
npm run dev      # servidor de desenvolvimento
npm run lint     # ESLint
npm test         # Vitest + Testing Library
npm run build    # build de produção
```

A CI (`.github/workflows/frontend-ci.yml`) roda lint, testes e build a cada
push que mexe no frontend.

## Design

Paleta de papel e capa de livro (verde pano de encadernação, dourado de
folha de rosto), tipografia Fraunces (display) + Inter (corpo) + IBM Plex
Mono (dados: scores, ids, datas). Sem framework de CSS — os tokens estão
centralizados em `src/styles/tokens.css` via custom properties.

Livros sem capa no Google Books ganham uma capa de pano gerada
(`BookCover`), com a cor escolhida de forma estável pelo título. A marca
(três livros numa prateleira) está em `components/Logo.jsx` e em
`public/favicon.svg`. O layout se adapta a telas estreitas (a partir de
~760px a navegação vira uma linha rolável).
