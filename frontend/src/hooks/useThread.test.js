import { threadReducer } from "./useThread";

const base = [
  { id: "a", kind: "typing", label: "…" },
  { id: "b", kind: "progress", steps: ["um"] },
];

test("push acrescenta no fim", () => {
  const thread = threadReducer(base, { type: "push", message: { id: "c", kind: "text" } });
  expect(thread.map((m) => m.id)).toEqual(["a", "b", "c"]);
});

test("update mescla as mudanças e preserva o id", () => {
  const thread = threadReducer(base, {
    type: "update",
    id: "a",
    changes: { id: "x", kind: "text", text: "pronto" },
  });
  expect(thread[0]).toEqual({ id: "a", kind: "text", label: "…", text: "pronto" });
  expect(thread[1]).toBe(base[1]);
});

test("appendStep acrescenta uma etapa ao progresso", () => {
  const thread = threadReducer(base, { type: "appendStep", id: "b", step: "dois" });
  expect(thread[1].steps).toEqual(["um", "dois"]);
});

test("ação desconhecida falha alto", () => {
  expect(() => threadReducer(base, { type: "nada" })).toThrow(/desconhecida/);
});
