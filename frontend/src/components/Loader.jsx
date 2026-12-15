import styles from "./Loader.module.css";

export default function Loader({ label = "Carregando…" }) {
  return (
    <div className={styles.loader} role="status">
      <span className={styles.mark} aria-hidden="true" />
      <span>{label}</span>
    </div>
  );
}
