import { BookOpen, RefreshCw, X } from "lucide-react";
import { useEffect, useRef } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import ChatComposer from "../components/chat/ChatComposer";
import ChatMessage from "../components/chat/ChatMessage";
import { useRecommendationChat } from "../hooks/useRecommendationChat";
import styles from "./RecommendationsPage.module.css";

export default function RecommendationsPage() {
  const navigate = useNavigate();
  const location = useLocation();
  const chat = useRecommendationChat({
    resumeGoalId: location.state?.resumeGoalId ?? null,
    onResumed: () => navigate(".", { replace: true, state: {} }),
  });

  const endRef = useRef(null);
  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [chat.thread]);

  const busy = chat.submitting || chat.searching;

  let quickActions = [];
  if (chat.searching) {
    quickActions = [
      { key: "cancel", icon: X, label: "Cancelar busca", onClick: chat.cancelSearch },
    ];
  } else if (chat.step === "ready") {
    quickActions = [
      {
        key: "refetch",
        icon: RefreshCw,
        label: "Buscar de novo",
        onClick: chat.refetch,
        disabled: busy || !chat.goalId,
      },
      {
        key: "historico",
        icon: BookOpen,
        label: "Ver histórico",
        onClick: () => navigate("/historico"),
      },
    ];
  }

  return (
    <div className={styles.page}>
      <div className={styles.header}>
        <div className="page-eyebrow">Para você</div>
        <h1>Conversa</h1>
      </div>

      <div className={styles.thread} role="log" aria-live="polite" aria-label="Conversa">
        {chat.thread.map((message, i) => (
          <ChatMessage
            key={message.id}
            message={message}
            continued={i > 0 && message.role !== "user" && chat.thread[i - 1].role !== "user"}
            busy={busy}
            booksInHistory={chat.booksInHistory}
            onAddToHistory={chat.addToHistory}
            onFeedback={chat.sendFeedback}
            onUndoRefinement={chat.undoRefinement}
          />
        ))}
        <div ref={endRef} />
      </div>

      <ChatComposer
        mode={chat.mode}
        onModeChange={chat.setMode}
        text={chat.text}
        onTextChange={chat.setText}
        nivel={chat.nivel}
        onNivelChange={chat.setNivel}
        onSubmit={chat.submit}
        submitting={chat.submitting}
        busy={busy}
        disabled={chat.step === "loading"}
        quickActions={quickActions}
        hasGoal={!!chat.goalId}
      />
    </div>
  );
}
