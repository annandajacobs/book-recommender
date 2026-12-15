import { QueryClient } from "@tanstack/react-query";

export function createQueryClient() {
  return new QueryClient({
    defaultOptions: {
      queries: {
        retry: 1,
        // Os dados só mudam pelas ações do próprio usuário, que já invalidam
        // o cache; recarregar ao voltar para a aba não traz nada novo.
        refetchOnWindowFocus: false,
      },
    },
  });
}
