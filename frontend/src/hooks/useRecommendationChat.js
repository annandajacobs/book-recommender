import { useEffect, useMemo, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import {
  goalsQuery,
  historyQuery,
  preferencesQuery,
  queryKeys,
  recommendationRunsQuery,
} from "../api/queries";
import { useThread } from "./useThread";

const NIVEL_LABELS = {
  iniciante: "iniciante",
  intermediario: "intermediário",
  avancado: "avançado",
};

const FEEDBACK_MENSAGENS = {
  interessa: "Anotado! Vou buscar mais livros nessa linha.",
  nao_interessa: "Entendido, não vou sugerir esse de novo nem livros muito parecidos.",
  ja_li: "Beleza, não vou sugerir esse de novo.",
};

const OBJETIVO_MAX_CHARS = 255;

const SAUDACAO = { role: "system", kind: "text", text: "Oi! Vamos achar sua próxima leitura." };

function foiCancelado(err) {
  return err?.name === "AbortError";
}

/**
 * Conduz a conversa de recomendação: carrega o contexto, interpreta cada
 * mensagem (objetivo novo, ajuste ou gênero), dispara as buscas e registra
 * feedback. A página só renderiza o que este hook devolve.
 *
 * - `resumeGoalId`: objetivo a retomar (vindo de "Meus pedidos").
 * - `onResumed`: chamado depois de retomar, para limpar o pedido da navegação.
 */
export function useRecommendationChat({ resumeGoalId = null, onResumed } = {}) {
  const queryClient = useQueryClient();
  const { thread, push, update, appendStep } = useThread([SAUDACAO]);

  const [goalId, setGoalId] = useState(null);
  const [prefs, setPrefs] = useState([]);
  const [step, setStep] = useState("loading"); // loading | ask_goal | ready
  const [mode, setMode] = useState("objetivo");
  const [text, setText] = useState("");
  const [nivel, setNivel] = useState(null);
  const [submitting, setSubmitting] = useState(false);
  const [searching, setSearching] = useState(false);

  const abortRef = useRef(null);
  const initialized = useRef(false);

  // Livros já no histórico de leitura: o card mostra "No seu histórico" em
  // vez do botão, inclusive depois de recarregar a página.
  const { data: historico } = useQuery(historyQuery());
  const booksInHistory = useMemo(
    () => new Set((historico ?? []).map((entry) => entry.book_id)),
    [historico],
  );

  // Sair da página cancela a busca em andamento.
  useEffect(() => () => abortRef.current?.abort(), []);

  function invalidar(...queryKeysList) {
    return Promise.all(
      queryKeysList.map((queryKey) => queryClient.invalidateQueries({ queryKey })),
    );
  }

  async function runRecommendations(gid) {
    const controller = new AbortController();
    abortRef.current = controller;
    setSearching(true);
    const progressId = push({ role: "system", kind: "progress", steps: [] });
    try {
      const data = await api.streamRecommendations(
        gid,
        ({ mensagem }) => appendStep(progressId, mensagem),
        controller.signal,
      );
      update(progressId, { kind: "books", payload: data });
    } catch (err) {
      update(
        progressId,
        foiCancelado(err)
          ? { kind: "text", text: "Busca cancelada." }
          : { kind: "error", text: err.message },
      );
    } finally {
      if (abortRef.current === controller) abortRef.current = null;
      setSearching(false);
    }
  }

  function cancelSearch() {
    abortRef.current?.abort();
  }

  // ---------- início da conversa ----------

  useEffect(() => {
    if (initialized.current) return;
    initialized.current = true;

    (async () => {
      let goals;
      let prefsData;
      try {
        [goals, prefsData] = await Promise.all([
          queryClient.fetchQuery(goalsQuery(false)),
          queryClient.fetchQuery(preferencesQuery()),
        ]);
      } catch (err) {
        push({ role: "system", kind: "error", text: err.message });
        return;
      }
      setPrefs(prefsData);

      if (goals.length === 0) {
        push({
          role: "system",
          kind: "text",
          text: "Você ainda não tem um objetivo de leitura. Me conta o que você quer ler agora — pode ser um tema, uma habilidade ou só um gênero.",
        });
        setStep("ask_goal");
        return;
      }

      const resumed = resumeGoalId ? goals.find((g) => g.id === resumeGoalId) : null;
      if (resumed) {
        await resumeGoal(resumed, prefsData);
        return;
      }

      const active = goals.find((g) => g.ativo) ?? goals[0];
      setGoalId(active.id);
      push({ role: "system", kind: "context", payload: { goal: active, prefs: prefsData } });
      await showLastRun(active.id);
      push({
        role: "system",
        kind: "text",
        text: 'Quer manter esse objetivo ou me contar outra coisa? Toque em "Buscar de novo", ajuste o pedido ("mais curto", "sem ser desse autor") ou digite um novo objetivo.',
      });
      setStep("ready");
    })();
    // Roda uma vez, ao abrir a conversa.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function resumeGoal(goal, prefsData) {
    let ativado;
    try {
      ativado = await api.activateGoal(goal.id);
    } catch (err) {
      push({ role: "system", kind: "error", text: err.message });
      setStep("ready");
      return;
    }
    invalidar(queryKeys.allGoals);
    setGoalId(ativado.id);
    onResumed?.();
    push({ role: "system", kind: "context", payload: { goal: ativado, prefs: prefsData } });
    setStep("ready");
    await runRecommendations(ativado.id);
  }

  // Ao voltar para a conversa, mostra a última rodada do objetivo em vez de
  // começar do zero. Se não der para carregar, a conversa segue sem ela.
  async function showLastRun(gid) {
    try {
      const runs = await queryClient.fetchQuery(recommendationRunsQuery(gid));
      if (runs.length > 0) {
        push({ role: "system", kind: "books", label: "Sua última rodada", payload: runs[0] });
      }
    } catch {
      // opcional
    }
  }

  // ---------- objetivo: novo ou ajuste ----------

  async function createGoalOrRefinement(texto) {
    push({ role: "user", kind: "text", text: texto });
    setSubmitting(true);
    const typingId = push({ role: "system", kind: "typing", label: "Interpretando seu pedido…" });
    try {
      // Com um objetivo em andamento, o agente decide se a mensagem o ajusta
      // ou se é um pedido novo.
      const intent = await api.interpretIntent(texto, "objetivo", goalId);
      setText("");

      if (intent.tipo === "ajuste" && goalId && intent.ajuste) {
        await applyRefinement(typingId, goalId, texto, intent.ajuste);
      } else {
        await startGoal(typingId, (intent.objetivo || texto).trim(), intent.nivel_conhecimento);
      }
    } catch (err) {
      update(typingId, { kind: "error", text: err.message });
    } finally {
      setSubmitting(false);
    }
  }

  async function applyRefinement(messageId, gid, texto, ajusteTexto) {
    const ajuste = await api.addRefinement(gid, { texto_original: texto, ajuste: ajusteTexto });
    invalidar(queryKeys.allGoals);
    update(messageId, {
      kind: "refinement",
      payload: { goalId: gid, ajuste, texto, desfeito: false },
    });
    setStep("ready");
    await runRecommendations(gid);
  }

  async function startGoal(messageId, objetivo, nivelDoTexto) {
    // Prioridade: nível escolhido manualmente > inferido do texto > padrão
    const nivelFinal = nivel ?? nivelDoTexto ?? "iniciante";
    const nivelInferido = !nivel && !!nivelDoTexto;
    const eraPrimeiroObjetivo = step === "ask_goal";

    // O backend desativa os objetivos anteriores ao criar o novo.
    const newGoal = await api.createGoal({
      objetivo: objetivo.slice(0, OBJETIVO_MAX_CHARS),
      nivel_conhecimento: nivelFinal,
    });
    invalidar(queryKeys.allGoals);
    setGoalId(newGoal.id);

    update(messageId, {
      kind: "text",
      text:
        `Anotado — "${newGoal.objetivo}" (nível ${NIVEL_LABELS[nivelFinal]}` +
        `${nivelInferido ? ", pelo que você contou" : ""}).`,
    });
    setStep("ready");

    await runRecommendations(newGoal.id);

    if (eraPrimeiroObjetivo && prefs.length === 0) {
      push({
        role: "system",
        kind: "text",
        text: "Se quiser, me conta um gênero que você curte — é opcional, só ajuda a refinar.",
      });
      setMode("genero");
    }
  }

  // O agente entendeu como ajuste, mas era um pedido novo: desfaz o ajuste e
  // cria o objetivo com o texto como foi digitado.
  async function undoRefinement(message) {
    const { goalId: gid, ajuste, texto } = message.payload;
    setSubmitting(true);
    try {
      await api.deleteRefinement(gid, ajuste.id);
      invalidar(queryKeys.allGoals);
      update(message.id, { payload: { ...message.payload, desfeito: true } });

      const typingId = push({ role: "system", kind: "typing", label: "Criando um novo pedido…" });
      try {
        await startGoal(typingId, texto, null);
      } catch (err) {
        update(typingId, { kind: "error", text: err.message });
      }
    } catch (err) {
      push({
        role: "system",
        kind: "error",
        text: `Não consegui desfazer o ajuste: ${err.message}`,
      });
    } finally {
      setSubmitting(false);
    }
  }

  // ---------- gêneros ----------

  async function createPreferences(texto) {
    push({ role: "user", kind: "text", text: texto });
    setSubmitting(true);
    const typingId = push({ role: "system", kind: "typing", label: "Identificando seus gêneros…" });
    try {
      const intent = await api.interpretIntent(texto, "genero");

      const jaExistentes = new Set(prefs.map((p) => p.genero.toLowerCase()));
      const novos = intent.generos.filter((g) => !jaExistentes.has(g.genero.toLowerCase()));

      const criadas = [];
      for (const g of novos) {
        try {
          criadas.push(await api.createPreference({ genero: g.genero, peso: g.peso }));
        } catch {
          // duplicata ou erro pontual: segue com os demais gêneros
        }
      }
      setText("");

      if (criadas.length === 0) {
        update(typingId, {
          kind: "text",
          text: "Não encontrei gêneros novos para salvar — talvez você já tivesse cadastrado esses.",
        });
        return;
      }

      setPrefs((prev) => [...prev, ...criadas]);
      invalidar(queryKeys.preferences);
      update(typingId, {
        kind: "text",
        text: `Beleza, vou considerar mais livros de ${criadas.map((p) => p.genero).join(", ")} a partir de agora.`,
      });
      if (goalId) await runRecommendations(goalId);
    } catch (err) {
      update(typingId, { kind: "error", text: err.message });
    } finally {
      setSubmitting(false);
    }
  }

  // ---------- ações ----------

  function submit() {
    const texto = text.trim();
    if (!texto || submitting || searching) return;
    if (mode === "genero") createPreferences(texto);
    else createGoalOrRefinement(texto);
  }

  async function refetch() {
    if (!goalId || searching) return;
    push({ role: "user", kind: "action", text: "Buscar recomendações de novo" });
    await runRecommendations(goalId);
  }

  async function addToHistory(book) {
    try {
      await api.createHistoryEntry({
        book_id: book.id,
        titulo: book.titulo,
        autor: book.autor,
        status: "lendo",
      });
    } catch (err) {
      if (err.status === 409) {
        // Já estava no histórico (outra aba, ou o cache ainda não sabia).
        invalidar(queryKeys.history);
        push({
          role: "system",
          kind: "text",
          text: `"${book.titulo}" já estava no seu histórico.`,
        });
        return;
      }
      push({
        role: "system",
        kind: "error",
        text: `Não consegui marcar "${book.titulo}" como lendo: ${err.message}`,
      });
      throw err; // o BookCard não deve se marcar como adicionado
    }
    invalidar(queryKeys.history);
    push({
      role: "system",
      kind: "text",
      text: `Marquei "${book.titulo}" como lendo. Dá pra ajustar o status no Histórico.`,
    });
  }

  async function sendFeedback(book, feedback) {
    try {
      const updated = await api.setRecommendationFeedback(book.recomendacao_id, feedback);
      if (feedback) {
        push({ role: "system", kind: "text", text: FEEDBACK_MENSAGENS[feedback] });
      }
      return updated;
    } catch (err) {
      push({
        role: "system",
        kind: "error",
        text: `Não consegui salvar sua opinião sobre "${book.titulo}": ${err.message}`,
      });
      throw err;
    }
  }

  return {
    thread,
    booksInHistory,
    step,
    goalId,
    mode,
    setMode,
    text,
    setText,
    nivel,
    setNivel,
    submitting,
    searching,
    submit,
    refetch,
    cancelSearch,
    addToHistory,
    sendFeedback,
    undoRefinement,
  };
}
