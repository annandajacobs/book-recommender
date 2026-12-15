import { useCallback, useReducer } from "react";

let contador = 0;
function novoId() {
  contador += 1;
  return `m${contador}`;
}

// As mensagens da conversa. Uma mensagem pode mudar depois de exibida: o
// "digitando…" vira a resposta, o progresso vira a lista de livros.
export function threadReducer(thread, action) {
  switch (action.type) {
    case "push":
      return [...thread, action.message];
    case "update":
      return thread.map((m) => (m.id === action.id ? { ...m, ...action.changes, id: m.id } : m));
    case "appendStep":
      return thread.map((m) =>
        m.id === action.id ? { ...m, steps: [...(m.steps ?? []), action.step] } : m
      );
    default:
      throw new Error(`Ação desconhecida: ${action.type}`);
  }
}

export function useThread(iniciais = []) {
  const [thread, dispatch] = useReducer(threadReducer, iniciais, (msgs) =>
    msgs.map((m) => ({ id: novoId(), ...m }))
  );

  const push = useCallback((message) => {
    const id = novoId();
    dispatch({ type: "push", message: { id, ...message } });
    return id;
  }, []);

  const update = useCallback((id, changes) => dispatch({ type: "update", id, changes }), []);

  const appendStep = useCallback(
    (id, step) => dispatch({ type: "appendStep", id, step }),
    []
  );

  return { thread, push, update, appendStep };
}
