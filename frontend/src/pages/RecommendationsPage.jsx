import { useEffect, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { api } from "../api/client";
import BookCard from "../components/BookCard";
import EmptyState from "../components/EmptyState";
import {
  ProgressBubble,
  SystemBubble,
  SystemContent,
  TypingBubble,
  UserBubble,
} from "../components/chat/MessageBubble";
import ChatComposer from "../components/chat/ChatComposer";

const NIVEL_LABELS = {
  iniciante: "iniciante",
  intermediario: "intermediário",
  avancado: "avançado",
};

// `pipeline` diz COMO os candidatos foram encontrados; `fallback_usado` diz
// se a avaliação pelo modelo falhou e a ordem veio só do score.
function pipelineNote({ pipeline, fallback_usado }) {
  const origem =
    pipeline === "legado"
      ? "Busca por palavras-chave no Google Books (a descoberta semântica não retornou resultados)"
      : "Descoberta semântica via modelo de linguagem, validada no Google Books";
  const avaliacao = fallback_usado
    ? " — ordenado por compatibilidade com seu perfil, sem avaliação do modelo."
    : ".";
  return origem + avaliacao;
}

const FEEDBACK_MENSAGENS = {
  interessa: "Anotado! Vou buscar mais livros nessa linha.",
  nao_interessa: "Entendido, não vou sugerir esse de novo nem livros muito parecidos.",
  ja_li: "Beleza, não vou sugerir esse de novo.",
};

function uid() {
  return Math.random().toString(36).slice(2) + Date.now().toString(36);
}

export default function RecommendationsPage() {
  const navigate = useNavigate();
  const location = useLocation();
  const resumeGoalId = location.state?.resumeGoalId ?? null;
  const [thread, setThread] = useState([]);
  const [goals, setGoals] = useState([]);
  const [prefs, setPrefs] = useState([]);
  const [goalId, setGoalId] = useState(null);
  const [step, setStep] = useState("loading");
  const [mode, setMode] = useState("objetivo");
  const [text, setText] = useState("");
  const [nivel, setNivel] = useState(null);
  const [submitting, setSubmitting] = useState(false);

  const endRef = useRef(null);
  const initialized = useRef(false);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [thread]);

  function push(msg) {
    const id = uid();
    setThread((prev) => [...prev, { id, ...msg }]);
    return id;
  }

  function resolve(id, msg) {
    setThread((prev) => prev.map((m) => (m.id === id ? { ...m, ...msg, id } : m)));
  }

  async function runRecommendations(gid) {
    const progressId = push({ role: "system", kind: "progress", steps: [] });
    try {
      const data = await api.streamRecommendations(gid, ({ mensagem }) => {
        setThread((prev) =>
          prev.map((m) => (m.id === progressId ? { ...m, steps: [...m.steps, mensagem] } : m))
        );
      });
      resolve(progressId, { role: "system", kind: "books", payload: data });
    } catch (err) {
      resolve(progressId, { role: "system", kind: "error", text: err.message });
    }
  }

  useEffect(() => {
    if (initialized.current) return;
    initialized.current = true;

    (async () => {
      push({
        role: "system",
        kind: "text",
        text: "Oi! Vamos achar sua próxima leitura. 📚",
      });

      let goalsData = [];
      let prefsData = [];
      try {
        [goalsData, prefsData] = await Promise.all([
          api.listGoals(false),
          api.listPreferences(),
        ]);
      } catch (err) {
        push({ role: "system", kind: "error", text: err.message });
        return;
      }

      setGoals(goalsData);
      setPrefs(prefsData);

      if (goalsData.length === 0) {
        push({
          role: "system",
          kind: "text",
          text: "Você ainda não tem um objetivo de leitura. Me conta o que você quer ler agora — pode ser um tema, uma habilidade ou só um gênero.",
        });
        setMode("objetivo");
        setStep("ask_goal");
        return;
      }

      const resumed = resumeGoalId ? goalsData.find((g) => g.id === resumeGoalId) : null;

      if (resumed) {
        const toDeativate = goalsData.filter((g) => g.ativo && g.id !== resumed.id);
        for (const g of toDeativate) {
          await api.updateGoal(g.id, { ativo: false });
        }
        if (!resumed.ativo) {
          await api.updateGoal(resumed.id, { ativo: true });
        }
        setGoals(goalsData.map((g) => ({...g, ativo: g.id === resumed.id})));
        setGoalId(resumed.id);
        navigate(".", { replace: true, state: {} });

        push({
          role: "system",
          kind: "context",
          payload: { goal: resumed, prefs: prefsData },
        });
        await runRecommendations(resumed.id);
        setMode("objetivo");
        setStep("ready");
        return;
      }

      const active = goalsData.find((g) => g.ativo) ?? goalsData[0];
      setGoalId(active.id);

      push({
        role: "system",
        kind: "context",
        payload: { goal: active, prefs: prefsData },
      });

      push({
        role: "system",
        kind: "text",
        text: "Quer manter esse objetivo ou me contar outra coisa? Toque em \"Buscar de novo\", ajuste o pedido (\"mais curto\", \"sem ser desse autor\") ou digite um novo objetivo.",
      });

      setMode("objetivo");
      setStep("ready");
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function handleCreateGoal(texto) {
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
      resolve(typingId, { role: "system", kind: "error", text: err.message });
    } finally {
      setSubmitting(false);
    }
  }

  async function applyRefinement(messageId, gid, texto, ajusteTexto) {
    const ajuste = await api.addRefinement(gid, { texto_original: texto, ajuste: ajusteTexto });
    setGoals((prev) =>
      prev.map((g) => (g.id === gid ? { ...g, ajustes: [...(g.ajustes ?? []), ajuste] } : g))
    );
    resolve(messageId, {
      role: "system",
      kind: "refinement",
      payload: { goalId: gid, ajuste, texto, desfeito: false },
    });
    await runRecommendations(gid);
    setStep("ready");
  }

  async function startGoal(messageId, objetivo, nivelDoTexto) {
    // Prioridade: nível escolhido manualmente > inferido do texto > padrão
    const nivelFinal = nivel ?? nivelDoTexto ?? "iniciante";
    const nivelInferido = !nivel && !!nivelDoTexto;

    const toDeactivate = goals.filter((g) => g.ativo);
    for (const g of toDeactivate) {
      await api.updateGoal(g.id, { ativo: false });
    }
    const newGoal = await api.createGoal({
      objetivo: objetivo.slice(0, 255),
      nivel_conhecimento: nivelFinal,
    });
    setGoals((prev) => [...prev.map((g) => ({ ...g, ativo: false })), newGoal]);
    setGoalId(newGoal.id);

    resolve(messageId, {
      role: "system",
      kind: "text",
      text:
        `Anotado — "${newGoal.objetivo}" (nível ${NIVEL_LABELS[nivelFinal]}` +
        `${nivelInferido ? ", pelo que você contou" : ""}).`,
    });

    await runRecommendations(newGoal.id);

    if (step === "ask_goal" && prefs.length === 0) {
      push({
        role: "system",
        kind: "text",
        text: "Se quiser, me conta um gênero que você curte — é opcional, só ajuda a refinar.",
      });
      setMode("genero");
    }
    setStep("ready");
  }

  // O agente entendeu como ajuste, mas era um pedido novo: desfaz o ajuste e
  // cria o objetivo com o texto como foi digitado.
  async function handleUndoRefinement(msg) {
    const { goalId: gid, ajuste, texto } = msg.payload;
    setSubmitting(true);
    try {
      await api.deleteRefinement(gid, ajuste.id);
      setGoals((prev) =>
        prev.map((g) =>
          g.id === gid ? { ...g, ajustes: (g.ajustes ?? []).filter((a) => a.id !== ajuste.id) } : g
        )
      );
      resolve(msg.id, { payload: { ...msg.payload, desfeito: true } });

      const typingId = push({ role: "system", kind: "typing", label: "Criando um novo pedido…" });
      try {
        await startGoal(typingId, texto, null);
      } catch (err) {
        resolve(typingId, { role: "system", kind: "error", text: err.message });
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

    async function handleCreatePreference(texto) {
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
        resolve(typingId, {
          role: "system",
          kind: "text",
          text: "Não encontrei gêneros novos para salvar — talvez você já tivesse cadastrado esses.",
        });
        return;
      }

      setPrefs((prev) => [...prev, ...criadas]);
      resolve(typingId, {
        role: "system",
        kind: "text",
        text: `Beleza, vou considerar mais livros de ${criadas.map((p) => p.genero).join(", ")} a partir de agora.`,
      });
      if (goalId) await runRecommendations(goalId);
    } catch (err) {
      resolve(typingId, { role: "system", kind: "error", text: err.message });
    } finally {
      setSubmitting(false);
    }
  }

  function handleSubmit() {
    if (!text.trim() || submitting) return;
    if (mode === "genero") handleCreatePreference(text);
    else handleCreateGoal(text);
  }

  async function handleRefetch() {
    if (!goalId) return;
    push({ role: "user", kind: "action", text: "🔄 Buscar recomendações de novo" });
    await runRecommendations(goalId);
  }

  async function handleAddToHistory(book) {
    try {
      await api.createHistoryEntry({
        book_id: book.id,
        titulo: book.titulo,
        autor: book.autor,
        status: "lendo",
      });
    } catch (err) {
      push({
        role: "system",
        kind: "error",
        text: `Não consegui marcar "${book.titulo}" como lendo: ${err.message}`,
      });
      throw err; // o BookCard não deve se marcar como adicionado
    }
    push({
      role: "system",
      kind: "text",
      text: `Marquei "${book.titulo}" como lendo. Dá pra ajustar o status no Histórico.`,
    });
  }

  async function handleFeedback(book, feedback) {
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

  const quickActions =
    step === "ready"
      ? [
          { key: "refetch", label: "🔄 Buscar de novo", onClick: handleRefetch },
          { key: "historico", label: "📖 Ver histórico", onClick: () => navigate("/historico") },
        ]
      : [];

  return (
    <div className="chat-page">
      <div className="chat-page-header">
        <div className="page-eyebrow">Para você</div>
        <h1>Conversa</h1>
      </div>

      <div className="chat-thread">
        {thread.map((msg) => {
          if (msg.kind === "typing") {
            return <TypingBubble key={msg.id} label={msg.label} />;
          }
          if (msg.kind === "progress") {
            return <ProgressBubble key={msg.id} steps={msg.steps} />;
          }
          if (msg.role === "user") {
            return <UserBubble key={msg.id}>{msg.text}</UserBubble>;
          }
          if (msg.kind === "error") {
            return (
              <SystemBubble key={msg.id}>
                <span className="msg-error">{msg.text}</span>
              </SystemBubble>
            );
          }
          if (msg.kind === "context") {
            const { goal, prefs: p } = msg.payload;
            return (
              <SystemContent key={msg.id} label="Contexto atual">
                <div className="context-chips">
                  <span className="goal-chip is-active">
                    <span>{goal.objetivo}</span>
                    <span className="level">{goal.nivel_conhecimento}</span>
                  </span>
                  {(goal.ajustes ?? []).map((a) => (
                    <span className="goal-chip" key={`ajuste-${a.id}`} title={a.texto_original}>
                      ✎ {a.ajuste}
                    </span>
                  ))}
                  {p.map((pref) => (
                    <span className="goal-chip" key={pref.id}>
                      {pref.genero}
                    </span>
                  ))}
                </div>
              </SystemContent>
            );
          }
          if (msg.kind === "refinement") {
            const { ajuste, desfeito } = msg.payload;
            return (
              <SystemBubble key={msg.id}>
                {desfeito ? (
                  <span>Ok, desconsiderei o ajuste “{ajuste.ajuste}”.</span>
                ) : (
                  <>
                    <span>
                      Entendi como um ajuste ao pedido atual: “{ajuste.ajuste}”. Vou buscar de
                      novo considerando isso.
                    </span>
                    <div className="composer-actions">
                      <button
                        type="button"
                        className="chip-action"
                        onClick={() => handleUndoRefinement(msg)}
                        disabled={submitting}
                      >
                        Não, é um pedido novo
                      </button>
                    </div>
                  </>
                )}
              </SystemBubble>
            );
          }
          if (msg.kind === "books") {
            const result = msg.payload;
            return (
              <SystemContent key={msg.id} label="Recomendações">
                {result.recomendacoes.length > 0 && (
                  <div className="pipeline-note">
                    <span
                      className={
                        "pipeline-dot" +
                        (result.pipeline === "legado" || result.fallback_usado ? " fallback" : "")
                      }
                    />
                    {pipelineNote(result)}
                  </div>
                )}
                {result.ajustes?.length > 0 && (
                  <div className="pipeline-note">
                    Considerando seus ajustes: {result.ajustes.join("; ")}.
                  </div>
                )}
                {result.recomendacoes.length === 0 ? (
                  <EmptyState
                    title="Nada encontrado para esse objetivo"
                    description="Nenhum dos livros que encontrei combina de verdade com o que você pediu. Tente descrever o objetivo de outro jeito ou adicionar preferências de gênero."
                  />
                ) : (
                  <div className="book-list">
                    {result.recomendacoes.map((book) => (
                      <BookCard
                        key={book.recomendacao_id ?? book.id}
                        book={book}
                        onAddToHistory={handleAddToHistory}
                        onFeedback={handleFeedback}
                      />
                    ))}
                  </div>
                )}
              </SystemContent>
            );
          }
          // text (system or fallback)
          return <SystemBubble key={msg.id}>{msg.text}</SystemBubble>;
        })}
        <div ref={endRef} />
      </div>

      <ChatComposer
        mode={mode}
        onModeChange={setMode}
        text={text}
        onTextChange={setText}
        nivel={nivel}
        onNivelChange={setNivel}
        onSubmit={handleSubmit}
        submitting={submitting}
        disabled={step === "loading"}
        quickActions={quickActions}
        hasGoal={!!goalId}
      />
    </div>
  );
}
