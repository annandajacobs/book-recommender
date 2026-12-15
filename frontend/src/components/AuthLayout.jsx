import styles from "../pages/AuthPage.module.css";
import Logo from "./Logo";

// Lombadas decorativas do painel: [altura %, tecido, inclinação em graus].
const LOMBADAS = [
  [78, 2, 0],
  [92, 4, 0],
  [70, 6, 0],
  [86, 3, 0],
  [64, 5, 0],
  [96, 2, 0],
  [74, 4, 9],
];

export default function AuthLayout({ tagline, children }) {
  return (
    <div className={styles.shell}>
      <aside className={styles.brandPanel} aria-hidden="true">
        <div className={styles.brandMark}>
          <Logo size={26} />
          <span>Book Recommender</span>
        </div>
        <p className={styles.brandQuote}>
          Conte o que você quer ler.
          <br />
          <em>A gente encontra o livro.</em>
        </p>
        <div className={styles.shelf}>
          {LOMBADAS.map(([altura, tecido, inclinacao], i) => (
            <span
              key={i}
              className={styles.spine}
              style={{
                height: `${altura}%`,
                background: `var(--cloth-${tecido})`,
                transform: inclinacao ? `rotate(${inclinacao}deg)` : undefined,
              }}
            />
          ))}
        </div>
      </aside>

      <main className={styles.formSide}>
        <div className={styles.card}>
          <div className={styles.mark}>
            <Logo size={24} className={styles.markLogo} />
            Book Recommender
          </div>
          <p className={styles.tagline}>{tagline}</p>
          {children}
        </div>
      </main>
    </div>
  );
}
