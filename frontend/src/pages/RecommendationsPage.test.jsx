import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ApiError, api } from "../api/client";
import { renderWithProviders } from "../test/render";
import RecommendationsPage from "./RecommendationsPage";

vi.mock("../api/client", () => ({
  ApiError: class ApiError extends Error {
    constructor(message, status) {
      super(message);
      this.status = status;
    }
  },
  api: {
    listHistory: vi.fn(),
    listGoals: vi.fn(),
    listPreferences: vi.fn(),
    listRecommendationHistory: vi.fn(),
    activateGoal: vi.fn(),
    createGoal: vi.fn(),
    interpretIntent: vi.fn(),
    addRefinement: vi.fn(),
    deleteRefinement: vi.fn(),
    streamRecommendations: vi.fn(),
    createPreference: vi.fn(),
    createHistoryEntry: vi.fn(),
    setRecommendationFeedback: vi.fn(),
  },
}));

const GOAL = {
  id: 1,
  objetivo: "fantasia épica",
  nivel_conhecimento: "iniciante",
  ativo: true,
  created_at: "2026-12-01T00:00:00Z",
  ajustes: [],
};

function rodada(titulos, extra = {}) {
  return {
    id: 99,
    goal_id: 1,
    objetivo: GOAL.objetivo,
    ajustes: [],
    pipeline: "descoberta",
    fallback_usado: false,
    recomendacoes: titulos.map((titulo, i) => ({
      id: `g-${titulo}`,
      titulo,
      posicao: i + 1,
      score_deterministico: 1,
      justificativa: "ok",
      recomendacao_id: i + 1,
    })),
    ...extra,
  };
}

const conversa = () => screen.getByRole("log", { name: "Conversa" });

async function enviar(texto) {
  await userEvent.type(screen.getByRole("textbox", { name: "Mensagem" }), `${texto}{Enter}`);
}

beforeEach(() => {
  vi.clearAllMocks();
  api.listPreferences.mockResolvedValue([]);
  api.listRecommendationHistory.mockResolvedValue([]);
  api.listHistory.mockResolvedValue([]);
});

test("sem objetivos, pede um e cria a partir da interpretação", async () => {
  api.listGoals.mockResolvedValue([]);
  api.interpretIntent.mockResolvedValue({
    tipo: "novo_objetivo",
    objetivo: "fantasia épica",
    nivel_conhecimento: null,
  });
  api.createGoal.mockResolvedValue(GOAL);
  api.streamRecommendations.mockImplementation(async (_id, onProgress) => {
    onProgress({ mensagem: "Pensando em livros…" });
    return rodada(["O Hobbit"]);
  });
  renderWithProviders(<RecommendationsPage />);

  await screen.findByText(/ainda não tem um objetivo/);
  await enviar("quero fantasia épica");

  expect(await screen.findByRole("link", { name: /O Hobbit/ })).toBeInTheDocument();
  expect(api.interpretIntent).toHaveBeenCalledWith("quero fantasia épica", "objetivo", null);
  expect(api.createGoal).toHaveBeenCalledWith({
    objetivo: "fantasia épica",
    nivel_conhecimento: "iniciante",
  });
  expect(screen.getByText(/Anotado — "fantasia épica"/)).toBeInTheDocument();
  // Primeiro objetivo e nenhuma preferência: convida a contar um gênero.
  expect(screen.getByText(/me conta um gênero/)).toBeInTheDocument();
});

test("com objetivo ativo, mostra a última rodada", async () => {
  api.listGoals.mockResolvedValue([GOAL]);
  api.listRecommendationHistory.mockResolvedValue([rodada(["Mistborn"])]);
  renderWithProviders(<RecommendationsPage />);

  expect(await screen.findByText("Sua última rodada")).toBeInTheDocument();
  expect(screen.getByRole("link", { name: /Mistborn/ })).toBeInTheDocument();
  expect(api.listRecommendationHistory).toHaveBeenCalledWith(1);
  expect(api.streamRecommendations).not.toHaveBeenCalled();
});

test("mensagem entendida como ajuste pode ser desfeita e virar pedido novo", async () => {
  api.listGoals.mockResolvedValue([GOAL]);
  api.interpretIntent.mockResolvedValue({ tipo: "ajuste", ajuste: "com menos de 300 páginas" });
  api.addRefinement.mockResolvedValue({ id: 5, ajuste: "com menos de 300 páginas" });
  api.deleteRefinement.mockResolvedValue(null);
  api.createGoal.mockResolvedValue({ ...GOAL, id: 2, objetivo: "algo mais curto" });
  api.streamRecommendations.mockResolvedValue(rodada(["O Hobbit"]));
  renderWithProviders(<RecommendationsPage />);
  await screen.findByText(/Quer manter esse objetivo/);

  await enviar("algo mais curto");

  expect(
    await screen.findByText(/Entendi como um ajuste ao pedido atual: “com menos de 300 páginas”/),
  ).toBeInTheDocument();
  expect(api.interpretIntent).toHaveBeenCalledWith("algo mais curto", "objetivo", 1);
  expect(api.addRefinement).toHaveBeenCalledWith(1, {
    texto_original: "algo mais curto",
    ajuste: "com menos de 300 páginas",
  });
  await waitFor(() => expect(api.streamRecommendations).toHaveBeenCalledTimes(1));

  await userEvent.click(await screen.findByRole("button", { name: "Não, é um pedido novo" }));

  expect(await screen.findByText(/desconsiderei o ajuste/)).toBeInTheDocument();
  expect(api.deleteRefinement).toHaveBeenCalledWith(1, 5);
  // O texto vai como foi digitado, sem nova interpretação.
  expect(api.createGoal).toHaveBeenCalledWith({
    objetivo: "algo mais curto",
    nivel_conhecimento: "iniciante",
  });
  expect(api.interpretIntent).toHaveBeenCalledTimes(1);
  await waitFor(() =>
    expect(api.streamRecommendations).toHaveBeenLastCalledWith(
      2,
      expect.any(Function),
      expect.any(AbortSignal),
    ),
  );
});

test("a busca em andamento pode ser cancelada", async () => {
  api.listGoals.mockResolvedValue([GOAL]);
  api.streamRecommendations.mockImplementation(
    (_id, onProgress, signal) =>
      new Promise((_resolve, reject) => {
        onProgress({ mensagem: "Conferindo no Google Books…" });
        signal.addEventListener("abort", () => reject(new DOMException("Abortada", "AbortError")));
      }),
  );
  renderWithProviders(<RecommendationsPage />);
  await screen.findByText(/Quer manter esse objetivo/);

  await userEvent.click(screen.getByRole("button", { name: /Buscar de novo/ }));
  expect(await within(conversa()).findByText("Conferindo no Google Books…")).toBeInTheDocument();

  await userEvent.click(screen.getByRole("button", { name: /Cancelar busca/ }));

  expect(await screen.findByText("Busca cancelada.")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /Buscar de novo/ })).toBeEnabled();
});

test("retomar um objetivo o ativa no backend e já busca", async () => {
  const antigo = { ...GOAL, id: 3, objetivo: "biografias", ativo: false };
  api.listGoals.mockResolvedValue([GOAL, antigo]);
  api.activateGoal.mockResolvedValue({ ...antigo, ativo: true });
  api.streamRecommendations.mockResolvedValue(rodada(["Einstein"]));
  renderWithProviders(<RecommendationsPage />, {
    route: "/recomendacoes",
    state: { resumeGoalId: 3 },
  });

  expect(await screen.findByRole("link", { name: /Einstein/ })).toBeInTheDocument();
  expect(api.activateGoal).toHaveBeenCalledWith(3);
  expect(api.streamRecommendations).toHaveBeenCalledWith(
    3,
    expect.any(Function),
    expect.any(AbortSignal),
  );
});

test("depois de recarregar, livro já no histórico continua marcado", async () => {
  api.listGoals.mockResolvedValue([GOAL]);
  api.listRecommendationHistory.mockResolvedValue([rodada(["Mistborn", "Elantris"])]);
  api.listHistory.mockResolvedValue([{ id: 7, book_id: "g-Mistborn", status: "lendo" }]);
  renderWithProviders(<RecommendationsPage />);

  const mistborn = (await screen.findByRole("link", { name: /Mistborn/ })).closest("article");
  const elantris = screen.getByRole("link", { name: /Elantris/ }).closest("article");

  await waitFor(() => expect(within(mistborn).getByText("No seu histórico")).toBeInTheDocument());
  expect(within(mistborn).queryByRole("button", { name: "Marcar como lendo" })).toBeNull();
  expect(within(elantris).getByRole("button", { name: "Marcar como lendo" })).toBeEnabled();
});

test("livro que o backend diz já estar no histórico é tratado como adicionado", async () => {
  api.listGoals.mockResolvedValue([GOAL]);
  api.listRecommendationHistory.mockResolvedValue([rodada(["Mistborn"])]);
  api.createHistoryEntry.mockRejectedValue(new ApiError("Já está no histórico", 409));
  renderWithProviders(<RecommendationsPage />);

  await userEvent.click(await screen.findByRole("button", { name: "Marcar como lendo" }));

  expect(await screen.findByText(/"Mistborn" já estava no seu histórico/)).toBeInTheDocument();
  expect(screen.getByText("No seu histórico")).toBeInTheDocument();
  expect(screen.queryByText(/Não consegui marcar/)).toBeNull();
});
