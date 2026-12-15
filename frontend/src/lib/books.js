// O Google Books às vezes devolve capas em http, bloqueadas em páginas https.
export function capaSegura(url) {
  return url ? url.replace(/^http:\/\//, "https://") : null;
}

export function linkGoogleBooks(bookId) {
  return `https://books.google.com/books?id=${encodeURIComponent(bookId)}`;
}

const TECIDOS = 6;

// Escolhe, de forma estável, um dos tecidos de capa (--cloth-1..6) pelo título.
export function tecidoDaCapa(titulo = "") {
  let hash = 0;
  for (const c of titulo) hash = (hash * 31 + c.codePointAt(0)) >>> 0;
  return (hash % TECIDOS) + 1;
}
