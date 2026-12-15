const API_URL = import.meta.env.VITE_API_URL || "http://localhost:8000";

const TOKEN_KEY = "estante_token";

export function getToken() {
  return localStorage.getItem(TOKEN_KEY);
}

export function setToken(token) {
  localStorage.setItem(TOKEN_KEY, token);
}

export function clearToken() {
  localStorage.removeItem(TOKEN_KEY);
}

export class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

function buildHeaders(auth) {
  const headers = { "Content-Type": "application/json" };
  if (auth) {
    const token = getToken();
    if (token) headers.Authorization = `Bearer ${token}`;
  }
  return headers;
}

function connectionError() {
  return new ApiError(
    "Não foi possível conectar à API. Ela está rodando em " + API_URL + "?",
    0
  );
}

async function errorFromResponse(response, path) {
  let data = null;
  try {
    data = await response.json();
  } catch {
    // corpo vazio ou não-JSON
  }
  const detail =
    (data && (data.detail || data.message)) ||
    `Erro ${response.status} ao chamar ${path}`;
  return new ApiError(
    typeof detail === "string" ? detail : JSON.stringify(detail),
    response.status
  );
}

async function request(path, { method = "GET", body, auth = true, signal } = {}) {
  const headers = buildHeaders(auth);

  let response;
  try {
    response = await fetch(`${API_URL}${path}`, {
      method,
      headers,
      body: body !== undefined ? JSON.stringify(body) : undefined,
      signal,
    });
  } catch {
    throw connectionError();
  }

  if (response.status === 204) return null;
  if (!response.ok) throw await errorFromResponse(response, path);

  try {
    return await response.json();
  } catch {
    return null; // corpo vazio ou não-JSON
  }
}

// Divide um buffer SSE em eventos completos ({ event, data }) e devolve o
// que sobrou (um evento ainda incompleto).
export function parseSseBuffer(buffer) {
  const eventos = [];
  let fim;
  while ((fim = buffer.indexOf("\n\n")) !== -1) {
    const bloco = buffer.slice(0, fim);
    buffer = buffer.slice(fim + 2);

    let event = "message";
    let data = "";
    for (const linha of bloco.split("\n")) {
      if (linha.startsWith("event:")) event = linha.slice(6).trim();
      else if (linha.startsWith("data:")) data += linha.slice(5).trim();
    }
    if (data) eventos.push({ event, data: JSON.parse(data) });
  }
  return { eventos, resto: buffer };
}

// Lê uma resposta Server-Sent Events via fetch (o EventSource do navegador
// só faz GET e não envia o header de autenticação). Chama onEvent para cada
// evento recebido: { event, data }.
async function streamRequest(path, { body, onEvent, signal }) {
  let response;
  try {
    response = await fetch(`${API_URL}${path}`, {
      method: "POST",
      headers: buildHeaders(true),
      body: JSON.stringify(body ?? {}),
      signal,
    });
  } catch (err) {
    if (err?.name === "AbortError") throw err;
    throw connectionError();
  }

  if (!response.ok) throw await errorFromResponse(response, path);

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    const { eventos, resto } = parseSseBuffer(buffer + decoder.decode(value, { stream: true }));
    buffer = resto;
    eventos.forEach(onEvent);
  }
}

// Gera recomendações acompanhando cada etapa do agente.
// onProgress recebe { etapa, mensagem }; resolve com o resultado final.
export async function streamRecommendations(goalId, onProgress, signal) {
  const path = "/api/v1/recommendations/stream";
  let resultado = null;

  await streamRequest(path, {
    body: { goal_id: goalId ?? null },
    signal,
    onEvent: ({ event, data }) => {
      if (event === "progresso") onProgress?.(data);
      else if (event === "resultado") resultado = data;
      else if (event === "erro") throw new ApiError(data.detail, data.status);
    },
  });

  if (!resultado) {
    throw new ApiError("A conexão terminou antes do resultado. Tente de novo.", 0);
  }
  return resultado;
}

export const api = {
  register: (payload) =>
    request("/api/v1/auth/register", { method: "POST", body: payload, auth: false }),
  login: (payload) =>
    request("/api/v1/auth/login", { method: "POST", body: payload, auth: false }),
  me: () => request("/api/v1/auth/me"),

  listGoals: (apenasAtivos = true) =>
    request(`/api/v1/goals/?apenas_ativos=${apenasAtivos}`),
  createGoal: (payload) => request("/api/v1/goals/", { method: "POST", body: payload }),
  updateGoal: (id, payload) =>
    request(`/api/v1/goals/${id}`, { method: "PATCH", body: payload }),
  // Torna o objetivo o único ativo (o backend desativa os demais).
  activateGoal: (id) => request(`/api/v1/goals/${id}/ativar`, { method: "POST" }),
  deleteGoal: (id) => request(`/api/v1/goals/${id}`, { method: "DELETE" }),
  // Ajustes: refinamentos do objetivo feitos na conversa ("mais curto"...).
  addRefinement: (goalId, payload) =>
    request(`/api/v1/goals/${goalId}/ajustes`, { method: "POST", body: payload }),
  deleteRefinement: (goalId, ajusteId) =>
    request(`/api/v1/goals/${goalId}/ajustes/${ajusteId}`, { method: "DELETE" }),

  listPreferences: () => request("/api/v1/preferences/"),
  createPreference: (payload) =>
    request("/api/v1/preferences/", { method: "POST", body: payload }),
  updatePreference: (id, payload) =>
    request(`/api/v1/preferences/${id}`, { method: "PATCH", body: payload }),
  deletePreference: (id) =>
    request(`/api/v1/preferences/${id}`, { method: "DELETE" }),

  // Com goalId (conversa em andamento), o agente decide se o texto é um
  // ajuste desse objetivo (tipo "ajuste") ou um pedido novo.
  interpretIntent: (texto, modo, goalId) =>
    request("/api/v1/intent/interpret", {
      method: "POST",
      body: { texto, modo, goal_id: goalId ?? null },
    }),

  // Gera e salva uma nova rodada, transmitindo o progresso de cada etapa.
  streamRecommendations,
  listRecommendationHistory: (goalId) =>
    request(`/api/v1/recommendations/historico${goalId ? `?goal_id=${goalId}` : ""}`),
  setRecommendationFeedback: (itemId, feedback) =>
    request(`/api/v1/recommendations/itens/${itemId}`, {
      method: "PATCH",
      body: { feedback },
    }),

  listHistory: (statusFiltro) =>
    request(
      `/api/v1/reading-history/${statusFiltro ? `?status_filtro=${statusFiltro}` : ""}`
    ),
  createHistoryEntry: (payload) =>
    request("/api/v1/reading-history/", { method: "POST", body: payload }),
  updateHistoryEntry: (id, payload) =>
    request(`/api/v1/reading-history/${id}`, { method: "PATCH", body: payload }),
  deleteHistoryEntry: (id) =>
    request(`/api/v1/reading-history/${id}`, { method: "DELETE" }),
};

