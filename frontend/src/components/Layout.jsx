import { NavLink, Outlet } from "react-router-dom";
import { useAuth } from "../context/auth-context";
import styles from "./Layout.module.css";
import Logo from "./Logo";

const NAV_ITEMS = [
  { to: "/recomendacoes", label: "Conversa" },
  { to: "/objetivos", label: "Meus pedidos" },
  { to: "/preferencias", label: "Preferências" },
  { to: "/historico", label: "Histórico" },
];

export default function Layout() {
  const { user, logout } = useAuth();

  return (
    <div className={styles.shell}>
      <header className={styles.topbar}>
        <div className={styles.topbarInner}>
          <NavLink to="/recomendacoes" className={styles.wordmark}>
            <Logo className={styles.logo} />
            <span>Book Recommender</span>
          </NavLink>
          <nav className={styles.nav} aria-label="Principal">
            {NAV_ITEMS.map((item) => (
              <NavLink
                key={item.to}
                to={item.to}
                className={({ isActive }) => styles.navLink + (isActive ? ` ${styles.active}` : "")}
              >
                {item.label}
              </NavLink>
            ))}
          </nav>
          <div className={styles.navUser}>
            {user && (
              <span className={styles.navEmail} title={user.email}>
                {user.email}
              </span>
            )}
            <button className={styles.logoutBtn} onClick={logout}>
              Sair
            </button>
          </div>
        </div>
      </header>
      <main className={styles.main}>
        <Outlet />
      </main>
    </div>
  );
}
