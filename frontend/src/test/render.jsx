import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";

// Renderiza com um cache novo (sem retry) e um roteador em memória.
export function renderWithProviders(ui, { route = "/", state } = {}) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={[{ pathname: route, state }]}>{ui}</MemoryRouter>
    </QueryClientProvider>
  );
}
