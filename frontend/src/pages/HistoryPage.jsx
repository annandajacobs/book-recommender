import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Meh, ThumbsDown, ThumbsUp } from "lucide-react";
import { api } from "../api/client";
import { queryKeys, useHistory, useInvalidatingMutation } from "../api/queries";
import EmptyState from "../components/EmptyState";
import Loader from "../components/Loader";
import styles from "./HistoryPage.module.css";

const STATUS_LABELS = {
  lendo: "Lendo",
  concluido: "Concluído",
  abandonado: "Abandonado",
};

const FEEDBACK_OPTIONS = [
  { value: "gostou", icon: ThumbsUp, label: "Gostou" },
  { value: "neutro", icon: Meh, label: "Neutro" },
  { value: "nao_gostou", icon: ThumbsDown, label: "Não gostou" },
];

// Atualiza na hora (otimista) e desfaz se a API recusar.
function useUpdateEntry() {
  const queryClient = useQueryClient();
  const key = queryKeys.history;

  return useMutation({
    mutationFn: ({ id, changes }) => api.updateHistoryEntry(id, changes),
    onMutate: async ({ id, changes }) => {
      await queryClient.cancelQueries({ queryKey: key });
      const anterior = queryClient.getQueryData(key);
      queryClient.setQueryData(key, (entries) =>
        entries?.map((e) => (e.id === id ? { ...e, ...changes } : e)),
      );
      return { anterior };
    },
    onError: (_err, _vars, context) => queryClient.setQueryData(key, context?.anterior),
    onSettled: () => queryClient.invalidateQueries({ queryKey: key }),
  });
}

export default function HistoryPage() {
  const historyQuery = useHistory();
  const atualizar = useUpdateEntry();
  const remover = useInvalidatingMutation(api.deleteHistoryEntry, [queryKeys.history]);

  function updateFeedback(entry, feedback) {
    const next = entry.feedback === feedback ? null : feedback;
    atualizar.mutate({ id: entry.id, changes: { feedback: next } });
  }

  const erro = historyQuery.error ?? atualizar.error ?? remover.error;
  const entries = historyQuery.data;

  return (
    <div>
      <div className="page-header">
        <div className="page-eyebrow">Sua estante</div>
        <h1>Histórico de leitura</h1>
        <p>Livros que você marcou a partir de recomendações, com status e feedback.</p>
      </div>

      {erro && <div className="error-banner">{erro.message}</div>}

      {historyQuery.isPending ? (
        <Loader label="Carregando histórico…" />
      ) : !entries ? null : entries.length === 0 ? (
        <EmptyState
          title="Nenhum livro no histórico ainda"
          description="Marque um livro como 'lendo' a partir da página de recomendações para começar."
        />
      ) : (
        <div className={styles.list}>
          {entries.map((entry) => (
            <div className={styles.row} key={entry.id}>
              <div className={styles.title}>
                <div className={styles.bookTitle}>{entry.titulo}</div>
                {entry.autor && <div className={styles.author}>{entry.autor}</div>}
              </div>

              <div className={styles.controls}>
                <select
                  className={styles.statusSelect}
                  value={entry.status}
                  aria-label={`Status de ${entry.titulo}`}
                  onChange={(e) =>
                    atualizar.mutate({ id: entry.id, changes: { status: e.target.value } })
                  }
                >
                  {Object.entries(STATUS_LABELS).map(([value, label]) => (
                    <option key={value} value={value}>
                      {label}
                    </option>
                  ))}
                </select>

                <div className={styles.feedbackButtons} role="group" aria-label="O que achou?">
                  {FEEDBACK_OPTIONS.map((opt) => (
                    <button
                      key={opt.value}
                      className={
                        styles.feedbackBtn +
                        (entry.feedback === opt.value ? ` ${styles.selected}` : "") +
                        (opt.value === "nao_gostou" ? ` ${styles.negative}` : "")
                      }
                      title={opt.label}
                      aria-label={opt.label}
                      aria-pressed={entry.feedback === opt.value}
                      onClick={() => updateFeedback(entry, opt.value)}
                    >
                      <opt.icon size={16} aria-hidden="true" />
                    </button>
                  ))}
                </div>

                <button
                  className="link-remove"
                  onClick={() => remover.mutate(entry.id)}
                  disabled={remover.isPending}
                >
                  remover
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
