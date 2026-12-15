import { BookCheck, Check, Star, ThumbsDown, ThumbsUp } from "lucide-react";
import { useState } from "react";
import { linkGoogleBooks } from "../lib/books";
import styles from "./BookCard.module.css";
import BookCover from "./BookCover";

const FEEDBACKS = [
  { value: "interessa", icon: ThumbsUp, label: "Me interessa" },
  { value: "nao_interessa", icon: ThumbsDown, label: "Não é pra mim" },
  { value: "ja_li", icon: BookCheck, label: "Já li" },
];

// `inHistory`: o livro já está no histórico de leitura salvo.
export default function BookCard({ book, inHistory = false, onAddToHistory, onFeedback }) {
  const [added, setAdded] = useState(false);
  const [adding, setAdding] = useState(false);
  const [feedback, setFeedback] = useState(book.feedback ?? null);
  const [savingFeedback, setSavingFeedback] = useState(false);

  async function handleFeedback(value) {
    // Clicar no feedback já marcado desfaz.
    const next = feedback === value ? null : value;
    setSavingFeedback(true);
    try {
      const updated = await onFeedback(book, next);
      setFeedback(updated?.feedback ?? null);
    } catch {
      // o erro já é exibido na conversa por quem chamou
    } finally {
      setSavingFeedback(false);
    }
  }

  async function handleAdd() {
    setAdding(true);
    try {
      await onAddToHistory(book);
      setAdded(true);
    } catch {
      // o erro já é exibido na conversa por quem chamou; o botão continua disponível
    } finally {
      setAdding(false);
    }
  }

  // O score não é uma porcentagem: começa em 1 e soma bônus de idioma,
  // gêneros favoritos e avaliação (sem teto fixo).
  const score = book.score_deterministico?.toFixed(1);
  const incerto = book.status_validacao === "incerto";
  const temFeedback = onFeedback && book.recomendacao_id;

  return (
    <article className={styles.card}>
      <BookCover titulo={book.titulo} thumbnail={book.thumbnail} />

      <div className={styles.main}>
        <div className={styles.eyebrow}>
          <span className={styles.position}>Nº {book.posicao}</span>
          <span className={styles.badges}>
            {incerto && (
              <span
                className={styles.uncertain}
                title="O Google Books não confirmou com certeza o título e o autor sugeridos."
              >
                a confirmar
              </span>
            )}
            {score && (
              <span
                className={styles.score}
                title="Score de compatibilidade com seu perfil (idioma, gêneros favoritos e avaliações). Quanto maior, melhor."
              >
                {score}
              </span>
            )}
          </span>
        </div>

        <h3 className={styles.title}>
          <a
            className={styles.titleLink}
            href={linkGoogleBooks(book.id)}
            target="_blank"
            rel="noreferrer"
          >
            {book.titulo}
            <span className="visually-hidden"> (abre no Google Books)</span>
          </a>
        </h3>
        {book.autor && <div className={styles.author}>{book.autor}</div>}

        {book.justificativa && <p className={styles.justificativa}>{book.justificativa}</p>}

        <div className={styles.meta}>
          {book.categorias?.slice(0, 3).map((c) => (
            <span className={styles.tag} key={c}>
              {c}
            </span>
          ))}
          {book.paginas && <span className={styles.info}>{book.paginas} páginas</span>}
          {book.average_rating != null && (
            <span className={`${styles.info} ${styles.rating}`}>
              <Star size={12} aria-hidden="true" />
              {book.average_rating.toFixed(1)}
              {book.ratings_count ? ` (${book.ratings_count})` : ""}
            </span>
          )}
        </div>

        {(temFeedback || onAddToHistory) && (
          <div className={styles.footer}>
            {temFeedback && (
              <div className={styles.feedback} role="group" aria-label="O que achou da sugestão?">
                {FEEDBACKS.map((f) => (
                  <button
                    key={f.value}
                    type="button"
                    className={
                      styles.feedbackPill + (feedback === f.value ? ` ${styles.active}` : "")
                    }
                    aria-pressed={feedback === f.value}
                    onClick={() => handleFeedback(f.value)}
                    disabled={savingFeedback}
                  >
                    <f.icon size={13} aria-hidden="true" />
                    {f.label}
                  </button>
                ))}
              </div>
            )}

            {onAddToHistory &&
              (added || inHistory ? (
                <span className={styles.added}>
                  <Check size={14} aria-hidden="true" />
                  No seu histórico
                </span>
              ) : (
                <button
                  type="button"
                  className={styles.addButton}
                  onClick={handleAdd}
                  disabled={adding}
                >
                  {adding ? "Adicionando…" : "Marcar como lendo"}
                </button>
              ))}
          </div>
        )}
      </div>
    </article>
  );
}
