import { useNavigate } from "react-router-dom";
import { api } from "../api/client";
import { queryKeys, useGoals, useInvalidatingMutation } from "../api/queries";
import EmptyState from "../components/EmptyState";
import Loader from "../components/Loader";
import styles from "./GoalsPage.module.css";

const NIVEL_LABELS = {
  iniciante: "Iniciante",
  intermediario: "Intermediário",
  avancado: "Avançado",
};

function maisRecentesPrimeiro(goals) {
  return [...goals].sort((a, b) => new Date(b.created_at) - new Date(a.created_at));
}

export default function GoalsPage() {
  const navigate = useNavigate();
  const goalsQuery = useGoals(false);
  const remover = useInvalidatingMutation(api.deleteGoal, [queryKeys.allGoals]);

  function handleResume(goal) {
    navigate("/recomendacoes", { state: { resumeGoalId: goal.id } });
  }

  const erro = goalsQuery.error ?? remover.error;
  const goals = goalsQuery.data ? maisRecentesPrimeiro(goalsQuery.data) : null;

  return (
    <div>
      <div className="page-header">
        <div className="page-eyebrow">O que você já pediu</div>
        <h1>Meus pedidos</h1>
        <p>
          Todos os seus objetivos de leitura ficam registrados aqui. Retome qualquer um deles para
          buscar recomendações de novo. Para pedir algo novo, é só acessar o chat novamente.
        </p>
      </div>

      {erro && <div className="error-banner">{erro.message}</div>}

      {goalsQuery.isPending ? (
        <Loader label="Carregando objetivos…" />
      ) : !goals ? null : goals.length === 0 ? (
        <EmptyState
          title="Nenhum pedido de recomendação ainda"
          description="Vá até o chat e conte o que você quer ler para começar."
        />
      ) : (
        <div className={styles.list}>
          {goals.map((goal) => (
            <div className={`${styles.row} ${goal.ativo ? styles.isActive : ""}`} key={goal.id}>
              <div className={styles.main}>
                <span className={styles.text}>{goal.objetivo}</span>
                <div className={styles.meta}>
                  {goal.ativo && <span className={styles.badge}>ativo</span>}
                  <span>{NIVEL_LABELS[goal.nivel_conhecimento]}</span>
                  <span aria-hidden="true">·</span>
                  <span>{new Date(goal.created_at).toLocaleDateString("pt-BR")}</span>
                  {goal.ajustes?.length > 0 && (
                    <>
                      <span aria-hidden="true">·</span>
                      <span>
                        {goal.ajustes.length} {goal.ajustes.length === 1 ? "ajuste" : "ajustes"}
                      </span>
                    </>
                  )}
                </div>
              </div>
              <div className={styles.actions}>
                <button className="btn btn-secondary" onClick={() => handleResume(goal)}>
                  {goal.ativo ? "Buscar recomendações" : "Retomar"}
                </button>
                <button
                  className="link-remove"
                  onClick={() => remover.mutate(goal.id)}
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
