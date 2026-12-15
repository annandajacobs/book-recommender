import { ApiError, parseSseBuffer, streamRecommendations } from "./client";

function sseResponse(chunks, { ok = true, status = 200 } = {}) {
  const encoder = new TextEncoder();
  const body = new ReadableStream({
    start(controller) {
      chunks.forEach((c) => controller.enqueue(encoder.encode(c)));
      controller.close();
    },
  });
  return { ok, status, body, json: async () => ({}) };
}

afterEach(() => {
  vi.unstubAllGlobals();
});

test("parseSseBuffer separa eventos completos e guarda o resto", () => {
  const { eventos, resto } = parseSseBuffer(
    'event: progresso\ndata: {"mensagem":"a"}\n\nevent: resultado\ndata: {"id'
  );
  expect(eventos).toEqual([{ event: "progresso", data: { mensagem: "a" } }]);
  expect(resto).toBe('event: resultado\ndata: {"id');
});

test("streamRecommendations repassa o progresso e resolve com o resultado", async () => {
  // Um evento quebrado entre dois pedaços da resposta.
  vi.stubGlobal(
    "fetch",
    vi.fn(async () =>
      sseResponse([
        'event: progresso\ndata: {"etapa":"descobrir","mensagem":"Pensando"}\n\nevent: resul',
        'tado\ndata: {"id": 7, "recomendacoes": []}\n\n',
      ])
    )
  );
  const progresso = [];

  const resultado = await streamRecommendations(3, (p) => progresso.push(p.mensagem));

  expect(progresso).toEqual(["Pensando"]);
  expect(resultado).toEqual({ id: 7, recomendacoes: [] });
  const [, opcoes] = fetch.mock.calls[0];
  expect(JSON.parse(opcoes.body)).toEqual({ goal_id: 3 });
});

test("evento de erro vira ApiError com o status do backend", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () =>
      sseResponse(['event: erro\ndata: {"status": 404, "detail": "Nenhum livro"}\n\n'])
    )
  );

  const promessa = streamRecommendations(1);

  await expect(promessa).rejects.toBeInstanceOf(ApiError);
  await expect(promessa).rejects.toMatchObject({ status: 404, message: "Nenhum livro" });
});

test("conexão encerrada sem resultado é um erro", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => sseResponse([])));
  await expect(streamRecommendations(1)).rejects.toThrow(/antes do resultado/);
});
