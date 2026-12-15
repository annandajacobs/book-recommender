// Leituras da API em cache (TanStack Query). As chaves ficam aqui para que
// quem altera um recurso saiba o que invalidar.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./client";

export const queryKeys = {
  goals: (apenasAtivos) => ["goals", { apenasAtivos }],
  allGoals: ["goals"],
  preferences: ["preferences"],
  history: ["reading-history"],
  recommendationRuns: (goalId) => ["recommendation-runs", { goalId }],
};

export const goalsQuery = (apenasAtivos = false) => ({
  queryKey: queryKeys.goals(apenasAtivos),
  queryFn: () => api.listGoals(apenasAtivos),
});

export const preferencesQuery = () => ({
  queryKey: queryKeys.preferences,
  queryFn: api.listPreferences,
});

export const historyQuery = () => ({
  queryKey: queryKeys.history,
  queryFn: () => api.listHistory(),
});

export const recommendationRunsQuery = (goalId) => ({
  queryKey: queryKeys.recommendationRuns(goalId),
  queryFn: () => api.listRecommendationHistory(goalId),
});

export function useGoals(apenasAtivos = false) {
  return useQuery(goalsQuery(apenasAtivos));
}

export function usePreferences() {
  return useQuery(preferencesQuery());
}

export function useHistory() {
  return useQuery(historyQuery());
}

// Mutação que, ao terminar (com sucesso ou erro), recarrega as chaves dadas.
export function useInvalidatingMutation(mutationFn, keysToInvalidate) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn,
    onSettled: () =>
      Promise.all(
        keysToInvalidate.map((queryKey) => queryClient.invalidateQueries({ queryKey }))
      ),
  });
}
