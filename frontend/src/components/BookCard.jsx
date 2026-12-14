import { useState } from "react";

const FEEDBACKS = [
  { value: "interessa", label: "👍 Me interessa" },
  { value: "nao_interessa", label: "👎 Não é pra mim" },
  { value: "ja_li", label: "📗 Já li" },
];

export default function BookCard({ book, onAddToHistory, onFeedback }) {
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
      setFeedback(updated.feedback ?? null);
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

  return (
    <article className="book-card">
      {book.thumbnail ? (
        <img className="book-cover" src={book.thumbnail} alt="" />
      ) : (
        <div className="book-cover-fallback" aria-hidden="true">
          {book.titulo?.[0] ?? "?"}
        </div>
      )}

      <div className="book-main">
        <div className="book-top">
          <div>
            <div className="book-title">
              {book.posicao}. {book.titulo}
            </div>
            {book.autor && <div className="book-author">{book.autor}</div>}
          </div>
          <span
            className="book-score"
            title="Score de compatibilidade com seu perfil (idioma, gêneros favoritos e avaliações). Quanto maior, melhor."
          >
            {score}
          </span>
        </div>

        {book.justificativa && (
          <p className="book-justificativa">{book.justificativa}</p>
        )}

        <div className="book-meta">
          {book.categorias?.slice(0, 3).map((c) => (
            <span className="book-tag" key={c}>
              {c}
            </span>
          ))}
          {book.paginas && <span className="book-rating">{book.paginas} páginas</span>}
          {book.average_rating != null && (
            <span className="book-rating">
              ★ {book.average_rating.toFixed(1)}
              {book.ratings_count ? ` (${book.ratings_count})` : ""}
            </span>
          )}
        </div>

        {onFeedback && book.recomendacao_id && (
          <div className="book-feedback" role="group" aria-label="O que achou da sugestão?">
            {FEEDBACKS.map((f) => (
              <button
                key={f.value}
                type="button"
                className={"feedback-pill" + (feedback === f.value ? " active" : "")}
                aria-pressed={feedback === f.value}
                onClick={() => handleFeedback(f.value)}
                disabled={savingFeedback}
              >
                {f.label}
              </button>
            ))}
          </div>
        )}

        <div className="book-actions">
          {added ? (
            <span className="added">Adicionado ao histórico ✓</span>
          ) : (
            <button onClick={handleAdd} disabled={adding}>
              {adding ? "Adicionando…" : "Marcar como lendo"}
            </button>
          )}
        </div>
      </div>
    </article>
  );
}
