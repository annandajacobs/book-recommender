import { useCallback, useEffect, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { api, clearToken, getToken, setToken } from "../api/client";
import { AuthContext } from "./auth-context";

export function AuthProvider({ children }) {
  const queryClient = useQueryClient();
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);

  const loadUser = useCallback(async () => {
    if (!getToken()) {
      setUser(null);
      setLoading(false);
      return;
    }
    try {
      setUser(await api.me());
    } catch {
      clearToken();
      setUser(null);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadUser();
  }, [loadUser]);

  async function login(email, senha) {
    const { access_token } = await api.login({ email, senha });
    // Nada em cache pode vazar de uma conta para outra.
    queryClient.clear();
    setToken(access_token);
    await loadUser();
  }

  async function register(nome, email, senha, idioma_preferido) {
    await api.register({ nome, email, senha, idioma_preferido });
    await login(email, senha);
  }

  function logout() {
    clearToken();
    queryClient.clear();
    setUser(null);
  }

  return (
    <AuthContext.Provider value={{ user, loading, login, register, logout }}>
      {children}
    </AuthContext.Provider>
  );
}
