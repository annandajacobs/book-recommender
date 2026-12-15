import { PencilLine, Undo2 } from "lucide-react";
import { pipelineNote } from "../../lib/recommendations";
import BookCard from "../BookCard";
import EmptyState from "../EmptyState";
import styles from "./ChatMessages.module.css";
import {
  ErrorBubble,
  ProgressBubble,
  SystemBubble,
  SystemContent,
  TypingBubble,
  UserBubble,
} from "./MessageBubble";

function ContextMessage({ goal, prefs, continued }) {
  return (
    <SystemContent label="Contexto atual" continued={continued}>
      <div className={styles.contextChips}>
        <span className={`${styles.goalChip} ${styles.isActive}`}>
          <span>{goal.objetivo}</span>
          <span className={styles.level}>{goal.nivel_conhecimento}</span>
        </span>
        {(goal.ajustes ?? []).map((a) => (
          <span
            className={`${styles.goalChip} ${styles.ajuste}`}
            key={`ajuste-${a.id}`}
            title={`Você disse: “${a.texto_original}”`}
          >
            <PencilLine size={12} aria-hidden="true" />
            {a.ajuste}
          </span>
        ))}
        {prefs.map((pref) => (
          <span className={`${styles.goalChip} ${styles.genre}`} key={pref.id}>
            {pref.genero}
          </span>
        ))}
      </div>
    </SystemContent>
  );
}

function BooksMessage({ result, label, continued, booksInHistory, onAddToHistory, onFeedback }) {
  const fallback = result.pipeline === "legado" || result.fallback_usado;

  return (
    <SystemContent label={label} continued={continued}>
      {result.recomendacoes.length > 0 && (
        <div className={styles.pipelineNote}>
          <span className={`${styles.pipelineDot} ${fallback ? styles.fallback : ""}`} />
          <span>{pipelineNote(result)}</span>
        </div>
      )}
      {result.ajustes?.length > 0 && (
        <div className={styles.ajustes}>
          <span className={styles.ajustesLabel}>Considerando</span>
          {result.ajustes.map((ajuste) => (
            <span className={`${styles.goalChip} ${styles.ajuste} ${styles.small}`} key={ajuste}>
              <PencilLine size={12} aria-hidden="true" />
              {ajuste}
            </span>
          ))}
        </div>
      )}
      {result.recomendacoes.length === 0 ? (
        <EmptyState
          title="Nada encontrado para esse objetivo"
          description="Nenhum dos livros que encontrei combina de verdade com o que você pediu. Tente descrever o objetivo de outro jeito ou adicionar preferências de gênero."
        />
      ) : (
        <div className={styles.bookList}>
          {result.recomendacoes.map((book) => (
            <BookCard
              key={book.recomendacao_id ?? book.id}
              book={book}
              inHistory={booksInHistory?.has(book.id) ?? false}
              onAddToHistory={onAddToHistory}
              onFeedback={onFeedback}
            />
          ))}
        </div>
      )}
    </SystemContent>
  );
}

function RefinementMessage({ ajuste, desfeito, onUndo, disabled, continued }) {
  if (desfeito) {
    return (
      <SystemBubble continued={continued}>
        Ok, desconsiderei o ajuste “{ajuste.ajuste}”.
      </SystemBubble>
    );
  }
  return (
    <SystemBubble continued={continued}>
      Entendi como um ajuste ao pedido atual: “{ajuste.ajuste}”. Vou buscar de novo considerando
      isso.
      <div className={styles.messageActions}>
        <button type="button" className="chip-action" onClick={onUndo} disabled={disabled}>
          <Undo2 size={13} aria-hidden="true" />
          Não, é um pedido novo
        </button>
      </div>
    </SystemBubble>
  );
}

// Renderiza uma mensagem da conversa conforme o `kind`.
// `continued`: a mensagem anterior também foi do sistema (não repete o avatar).
export default function ChatMessage({
  message,
  continued = false,
  busy,
  booksInHistory,
  onAddToHistory,
  onFeedback,
  onUndoRefinement,
}) {
  switch (message.kind) {
    case "typing":
      return <TypingBubble label={message.label} continued={continued} />;
    case "progress":
      return <ProgressBubble steps={message.steps} continued={continued} />;
    case "error":
      return <ErrorBubble continued={continued}>{message.text}</ErrorBubble>;
    case "context":
      return (
        <ContextMessage
          goal={message.payload.goal}
          prefs={message.payload.prefs}
          continued={continued}
        />
      );
    case "books":
      return (
        <BooksMessage
          result={message.payload}
          label={message.label ?? "Recomendações"}
          continued={continued}
          booksInHistory={booksInHistory}
          onAddToHistory={onAddToHistory}
          onFeedback={onFeedback}
        />
      );
    case "refinement":
      return (
        <RefinementMessage
          ajuste={message.payload.ajuste}
          desfeito={message.payload.desfeito}
          disabled={busy}
          continued={continued}
          onUndo={() => onUndoRefinement(message)}
        />
      );
    default:
      return message.role === "user" ? (
        <UserBubble>{message.text}</UserBubble>
      ) : (
        <SystemBubble continued={continued}>{message.text}</SystemBubble>
      );
  }
}
