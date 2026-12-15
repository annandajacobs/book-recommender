import { Library, SendHorizontal, Target } from "lucide-react";
import { useLayoutEffect, useRef } from "react";
import styles from "./ChatComposer.module.css";

const NIVEIS = [
  { value: null, label: "Automático" },
  { value: "iniciante", label: "Iniciante" },
  { value: "intermediario", label: "Intermediário" },
  { value: "avancado", label: "Avançado" },
];

const ALTURA_MAXIMA = 160;

export default function ChatComposer({
  mode,
  onModeChange,
  text,
  onTextChange,
  nivel,
  onNivelChange,
  onSubmit,
  submitting,
  busy = false,
  disabled,
  quickActions,
  hasGoal = false,
}) {
  const textareaRef = useRef(null);

  // O campo cresce com o texto, até ALTURA_MAXIMA (depois rola).
  useLayoutEffect(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, ALTURA_MAXIMA)}px`;
  }, [text]);

  const placeholder =
    mode === "genero"
      ? "Ex.: amo ficção científica e fantasia, mas não curto romance"
      : hasGoal
        ? 'Ajuste o pedido ("mais curto", "sem ser desse autor") ou conte outra coisa…'
        : "Descreva com suas palavras o que você quer ler agora…";

  const podeEnviar = !disabled && !submitting && !busy && text.trim().length > 0;

  function handleKeyDown(e) {
    // Enter envia; Shift+Enter quebra a linha. Durante a composição de
    // acentos (IME), o Enter confirma o caractere e não envia.
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      if (podeEnviar) onSubmit();
    }
  }

  return (
    <div className={styles.composer}>
      {quickActions && quickActions.length > 0 && (
        <div className={styles.actions}>
          {quickActions.map((action) => (
            <button
              key={action.key}
              type="button"
              className="chip-action"
              onClick={action.onClick}
              disabled={action.disabled}
            >
              {action.icon && <action.icon size={14} aria-hidden="true" />}
              {action.label}
            </button>
          ))}
        </div>
      )}

      <form
        className={styles.box}
        onSubmit={(e) => {
          e.preventDefault();
          if (podeEnviar) onSubmit();
        }}
      >
        <textarea
          ref={textareaRef}
          className={styles.input}
          rows={1}
          value={text}
          placeholder={placeholder}
          aria-label="Mensagem"
          aria-describedby="composer-hint"
          onChange={(e) => onTextChange(e.target.value)}
          onKeyDown={handleKeyDown}
          disabled={disabled}
        />

        <div className={styles.bottom}>
          <div className={styles.toolbar}>
            <div className={styles.segmented} role="group" aria-label="Tipo de mensagem">
              <button
                type="button"
                className={styles.segment + (mode === "objetivo" ? ` ${styles.active}` : "")}
                aria-pressed={mode === "objetivo"}
                onClick={() => onModeChange("objetivo")}
              >
                <Target size={14} aria-hidden="true" />
                Objetivo
              </button>
              <button
                type="button"
                className={styles.segment + (mode === "genero" ? ` ${styles.active}` : "")}
                aria-pressed={mode === "genero"}
                onClick={() => onModeChange("genero")}
              >
                <Library size={14} aria-hidden="true" />
                Gênero
              </button>
            </div>

            {mode === "objetivo" && (
              <div className={styles.nivelPills} role="group" aria-label="Nível de conhecimento">
                {NIVEIS.map((n) => (
                  <button
                    key={n.value ?? "auto"}
                    type="button"
                    className={styles.nivelPill + (nivel === n.value ? ` ${styles.active}` : "")}
                    aria-pressed={nivel === n.value}
                    onClick={() => onNivelChange(n.value)}
                  >
                    {n.label}
                  </button>
                ))}
              </div>
            )}
          </div>

          <button className={`btn ${styles.send}`} type="submit" disabled={!podeEnviar}>
            {submitting ? "Enviando…" : "Enviar"}
            <SendHorizontal size={15} aria-hidden="true" />
          </button>
        </div>
      </form>
      <div id="composer-hint" className={styles.hint}>
        Enter envia · Shift+Enter quebra a linha
      </div>
    </div>
  );
}
