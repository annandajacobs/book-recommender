import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import BookCard from "./BookCard";

const livro = {
  id: "abc 1",
  titulo: "Duna",
  autor: "Frank Herbert",
  thumbnail: "http://books.google.com/capa.jpg",
  posicao: 1,
  score_deterministico: 2.345,
  justificativa: "Ficção científica clássica.",
  paginas: 680,
  status_validacao: "validado",
  recomendacao_id: 10,
  feedback: null,
};

test("mostra link para o Google Books, capa em https e páginas", () => {
  const { container } = render(<BookCard book={livro} />);

  expect(screen.getByRole("link", { name: /Duna/ })).toHaveAttribute(
    "href",
    "https://books.google.com/books?id=abc%201"
  );
  expect(container.querySelector("img")).toHaveAttribute(
    "src",
    "https://books.google.com/capa.jpg"
  );
  expect(screen.getByText("680 páginas")).toBeInTheDocument();
  expect(screen.getByText("2.3")).toBeInTheDocument();
  expect(screen.queryByText("a confirmar")).not.toBeInTheDocument();
});

test("sinaliza livro com validação incerta", () => {
  render(<BookCard book={{ ...livro, status_validacao: "incerto" }} />);
  expect(screen.getByText("a confirmar")).toBeInTheDocument();
});

test("feedback marca e, clicado de novo, desfaz", async () => {
  const onFeedback = vi.fn(async (_book, feedback) => ({ feedback }));
  render(<BookCard book={livro} onFeedback={onFeedback} />);
  const botao = screen.getByRole("button", { name: /Me interessa/ });

  await userEvent.click(botao);
  expect(onFeedback).toHaveBeenLastCalledWith(livro, "interessa");
  expect(botao).toHaveAttribute("aria-pressed", "true");

  await userEvent.click(botao);
  expect(onFeedback).toHaveBeenLastCalledWith(livro, null);
  expect(botao).toHaveAttribute("aria-pressed", "false");
});

test("livro já no histórico não oferece marcar como lendo de novo", () => {
  render(<BookCard book={livro} inHistory onAddToHistory={vi.fn()} />);

  expect(screen.getByText("No seu histórico")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Marcar como lendo" })).not.toBeInTheDocument();
});

test("se marcar como lendo falhar, o botão continua disponível", async () => {
  const onAddToHistory = vi.fn(async () => {
    throw new Error("fora do ar");
  });
  render(<BookCard book={livro} onAddToHistory={onAddToHistory} />);

  await userEvent.click(screen.getByRole("button", { name: "Marcar como lendo" }));

  expect(screen.getByRole("button", { name: "Marcar como lendo" })).toBeEnabled();
});
