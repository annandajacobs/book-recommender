import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import ChatComposer from "./ChatComposer";

function Composer({ onSubmit, ...props }) {
  const [text, setText] = useState("");
  return (
    <ChatComposer
      mode="objetivo"
      onModeChange={() => {}}
      text={text}
      onTextChange={setText}
      nivel={null}
      onNivelChange={() => {}}
      onSubmit={onSubmit}
      submitting={false}
      disabled={false}
      {...props}
    />
  );
}

test("Enter envia e Shift+Enter quebra a linha", async () => {
  const onSubmit = vi.fn();
  render(<Composer onSubmit={onSubmit} />);
  const campo = screen.getByRole("textbox", { name: "Mensagem" });

  await userEvent.type(campo, "fantasia{Shift>}{Enter}{/Shift}curta");
  expect(onSubmit).not.toHaveBeenCalled();
  expect(campo).toHaveValue("fantasia\ncurta");

  await userEvent.type(campo, "{Enter}");
  expect(onSubmit).toHaveBeenCalledTimes(1);
});

test("não envia texto vazio nem enquanto ocupado", async () => {
  const onSubmit = vi.fn();
  const { rerender } = render(<Composer onSubmit={onSubmit} />);
  const campo = screen.getByRole("textbox", { name: "Mensagem" });

  await userEvent.type(campo, "   {Enter}");
  expect(onSubmit).not.toHaveBeenCalled();

  rerender(<Composer onSubmit={onSubmit} busy />);
  await userEvent.type(campo, "algo{Enter}");
  expect(onSubmit).not.toHaveBeenCalled();
  expect(screen.getByRole("button", { name: "Enviar" })).toBeDisabled();
});

test("placeholder sugere ajustes quando há objetivo", () => {
  render(<Composer onSubmit={() => {}} hasGoal />);
  expect(screen.getByRole("textbox")).toHaveAttribute(
    "placeholder",
    expect.stringContaining("Ajuste o pedido")
  );
});
