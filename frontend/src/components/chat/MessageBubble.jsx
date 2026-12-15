import { Check } from "lucide-react";
import Logo from "../Logo";
import styles from "./MessageBubble.module.css";

// Avatar do sistema. Em mensagens seguidas (`continued`), só reserva o espaço
// para manter o alinhamento, sem repetir o ícone.
function Avatar({ continued }) {
  if (continued) return <span className={styles.avatarSpacer} aria-hidden="true" />;
  return (
    <span className={styles.avatar} aria-hidden="true">
      <Logo size={16} />
    </span>
  );
}

export function SystemBubble({ label, continued = false, children }) {
  return (
    <div className={`${styles.msg} ${continued ? styles.continued : ""}`}>
      <Avatar continued={continued} />
      <div className={styles.body}>
        {label && <div className={styles.label}>{label}</div>}
        <div className={styles.bubble}>{children}</div>
      </div>
    </div>
  );
}

export function UserBubble({ children }) {
  return (
    <div className={`${styles.msg} ${styles.user}`}>
      <div className={styles.body}>
        <div className={styles.bubble}>{children}</div>
      </div>
    </div>
  );
}

export function ErrorBubble({ continued, children }) {
  return (
    <SystemBubble continued={continued}>
      <span className={styles.error}>{children}</span>
    </SystemBubble>
  );
}

// Conteúdo estruturado (lista de livros, contexto): fica sob o avatar do
// sistema sem a moldura de balão, para os cards manterem o próprio estilo.
export function SystemContent({ label, continued = false, children }) {
  return (
    <div className={`${styles.msg} ${continued ? styles.continued : ""}`}>
      <Avatar continued={continued} />
      <div className={`${styles.body} ${styles.bodyWide}`}>
        {label && <div className={styles.label}>{label}</div>}
        {children}
      </div>
    </div>
  );
}

function Typing({ label }) {
  return (
    <div className={styles.typing}>
      <span className={styles.typingDots} aria-hidden="true">
        <span />
        <span />
        <span />
      </span>
      <span className={styles.typingLabel}>{label}</span>
    </div>
  );
}

export function TypingBubble({ label = "Pensando…", continued }) {
  return (
    <div className={`${styles.msg} ${continued ? styles.continued : ""}`}>
      <Avatar continued={continued} />
      <div className={styles.body}>
        <div className={`${styles.bubble} ${styles.quiet}`} role="status">
          <Typing label={label} />
        </div>
      </div>
    </div>
  );
}

// Progresso do agente: etapas concluídas com um check e a atual com os pontinhos.
export function ProgressBubble({ steps, label = "Começando…", continued }) {
  const atual = steps.length > 0 ? steps[steps.length - 1] : label;
  const concluidas = steps.slice(0, -1);

  return (
    <div className={`${styles.msg} ${continued ? styles.continued : ""}`}>
      <Avatar continued={continued} />
      <div className={styles.body}>
        <div className={`${styles.bubble} ${styles.quiet} ${styles.progress}`} role="status">
          {concluidas.length > 0 && (
            <ul className={styles.progressSteps}>
              {concluidas.map((passo, i) => (
                <li key={i}>
                  <Check className={styles.progressCheck} size={14} aria-hidden="true" />
                  {passo}
                </li>
              ))}
            </ul>
          )}
          <Typing label={atual} />
        </div>
      </div>
    </div>
  );
}
