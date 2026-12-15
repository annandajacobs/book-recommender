import { capaSegura, tecidoDaCapa } from "../lib/books";
import styles from "./BookCover.module.css";

// Capa do Google Books ou, sem imagem, uma capa de pano gerada com a
// inicial do título em dourado.
export default function BookCover({ titulo, thumbnail }) {
  const capa = capaSegura(thumbnail);
  if (capa) {
    return <img className={styles.cover} src={capa} alt="" loading="lazy" />;
  }
  return (
    <div
      className={`${styles.cover} ${styles.generated}`}
      style={{ "--cloth": `var(--cloth-${tecidoDaCapa(titulo)})` }}
      aria-hidden="true"
    >
      <span className={styles.rule} />
      <span className={styles.initial}>{titulo?.trim()?.[0] ?? "?"}</span>
      <span className={styles.rule} />
    </div>
  );
}
