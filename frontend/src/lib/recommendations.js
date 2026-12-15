// `pipeline` diz COMO os candidatos foram encontrados; `fallback_usado` diz
// se a avaliação pelo modelo falhou e a ordem veio só do score.
export function pipelineNote({ pipeline, fallback_usado }) {
  const origem =
    pipeline === "legado"
      ? "Busca por palavras-chave no Google Books (a descoberta semântica não retornou resultados)"
      : "Descoberta semântica via modelo de linguagem, validada no Google Books";
  const avaliacao = fallback_usado
    ? " — ordenado por compatibilidade com seu perfil, sem avaliação do modelo."
    : ".";
  return origem + avaliacao;
}
