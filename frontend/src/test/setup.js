import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach } from "vitest";

afterEach(() => {
  cleanup();
});

// jsdom não implementa scrollIntoView (usado para rolar a conversa).
Element.prototype.scrollIntoView = () => {};

// O Node 25 expõe um `localStorage` global próprio que, sem
// --localstorage-file, não funciona e encobre o do jsdom. Nos testes, um
// armazenamento em memória basta.
if (typeof globalThis.localStorage?.getItem !== "function") {
  const dados = new Map();
  const storage = {
    getItem: (k) => (dados.has(k) ? dados.get(k) : null),
    setItem: (k, v) => dados.set(k, String(v)),
    removeItem: (k) => dados.delete(k),
    clear: () => dados.clear(),
    key: (i) => [...dados.keys()][i] ?? null,
    get length() {
      return dados.size;
    },
  };
  Object.defineProperty(globalThis, "localStorage", { value: storage, configurable: true });
}
