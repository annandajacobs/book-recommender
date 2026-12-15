import ReactDOM from "react-dom/client";
import { QueryClientProvider } from "@tanstack/react-query";
// Os estilos globais vêm antes dos componentes: assim os CSS Modules, que
// são carregados depois, podem sobrescrever os primitivos (.btn, .form-panel).
import "./styles/tokens.css";
import "./styles/base.css";
import App from "./App";
import { createQueryClient } from "./api/queryClient";

const queryClient = createQueryClient();

ReactDOM.createRoot(document.getElementById("root")).render(
  <QueryClientProvider client={queryClient}>
    <App />
  </QueryClientProvider>
);
