import { useState } from "react";
import { api } from "../api/client";
import { queryKeys, useInvalidatingMutation, usePreferences } from "../api/queries";
import EmptyState from "../components/EmptyState";
import Loader from "../components/Loader";
import styles from "./PreferencesPage.module.css";

function PreferenceRow({ pref, onCommitWeight, onRemove, removing }) {
  // O slider mexe só no valor local; a API é chamada ao soltar.
  const [peso, setPeso] = useState(pref.peso);

  return (
    <div className={styles.row}>
      <span className={styles.genre}>{pref.genero}</span>
      <div className={styles.range}>
        <input
          type="range"
          min="0"
          max="1"
          step="0.05"
          value={peso}
          aria-label={`Peso de ${pref.genero}`}
          onChange={(e) => setPeso(parseFloat(e.target.value))}
          onPointerUp={() => onCommitWeight(pref, peso)}
          onKeyUp={() => onCommitWeight(pref, peso)}
        />
        <span className={styles.value}>{peso.toFixed(2)}</span>
      </div>
      <button className="link-remove" onClick={() => onRemove(pref)} disabled={removing}>
        remover
      </button>
    </div>
  );
}

export default function PreferencesPage() {
  const [genero, setGenero] = useState("");
  const prefsQuery = usePreferences();

  const criar = useInvalidatingMutation(api.createPreference, [queryKeys.preferences]);
  const atualizarPeso = useInvalidatingMutation(
    ({ id, peso }) => api.updatePreference(id, { peso }),
    [queryKeys.preferences]
  );
  const remover = useInvalidatingMutation(api.deletePreference, [queryKeys.preferences]);

  function handleCreate(e) {
    e.preventDefault();
    if (!genero.trim()) return;
    criar.mutate({ genero: genero.trim(), peso: 0.5 }, { onSuccess: () => setGenero("") });
  }

  function commitWeight(pref, peso) {
    if (peso !== pref.peso) atualizarPeso.mutate({ id: pref.id, peso });
  }

  const erroLista = prefsQuery.error ?? atualizarPeso.error ?? remover.error;
  const prefs = prefsQuery.data;

  return (
    <div>
      <div className="page-header">
        <div className="page-eyebrow">Como você lê</div>
        <h1>Preferências de gênero</h1>
        <p>
          O peso indica o quanto cada gênero pesa no ranqueamento das suas recomendações: 0 quase
          ignora o gênero, 1 prioriza fortemente.
        </p>
      </div>

      {erroLista && <div className="error-banner">{erroLista.message}</div>}

      {prefsQuery.isPending ? (
        <Loader label="Carregando preferências…" />
      ) : !prefs ? null : prefs.length === 0 ? (
        <EmptyState
          title="Nenhuma preferência ainda"
          description="Adicione gêneros que você gosta para refinar suas recomendações."
        />
      ) : (
        <div className="section">
          <div className={`form-panel ${styles.panel}`}>
            {prefs.map((pref) => (
              <PreferenceRow
                key={`${pref.id}-${pref.peso}`}
                pref={pref}
                onCommitWeight={commitWeight}
                onRemove={(p) => remover.mutate(p.id)}
                removing={remover.isPending}
              />
            ))}
          </div>
        </div>
      )}

      <div className="section-label">Novo gênero</div>
      <div className="form-panel">
        {criar.error && <div className="error-banner">{criar.error.message}</div>}
        <form onSubmit={handleCreate}>
          <div className="field">
            <label htmlFor="genero">Gênero</label>
            <input
              id="genero"
              type="text"
              placeholder="Ex.: ficção científica, biografia, poesia"
              value={genero}
              onChange={(e) => setGenero(e.target.value)}
              required
            />
          </div>
          <button className="btn" type="submit" disabled={criar.isPending}>
            {criar.isPending ? "Salvando…" : "Adicionar gênero"}
          </button>
        </form>
      </div>
    </div>
  );
}
