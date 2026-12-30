import { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { Button, Header, SquareButton, ThemeProvider } from "@mutating/ui/react";
import "@mutating/ui/styles.css";
import "./shell.css";
import { ApiError, request } from "./api";
import { Icon } from "./icons";
import { Tariffs } from "./Tariffs";
import { Login } from "./Login";

type Metrics = { users: number; computers: number };
const tariffs = location.pathname === "/tariffs";
const page = tariffs ? "Тарифы" : "Обзор";
document.title = page + " — Intra";

function Dashboard() {
  const [data, setData] = useState<Metrics>();
  const [error, setError] = useState("");
  useEffect(() => {
    request<Metrics>("dashboard").then(setData).catch(error => setError(error.message));
  }, []);

  return <>
    <div className="heading"><h1>Обзор</h1></div>
    {error ? <Failure message={error} /> : !data ? <p role="status">Загрузка…</p> :
      <div className="metrics">
        <section className="metric tmc-surface">
          <h2><Icon name="users" size={25} />Пользователи платформы</h2>
          <strong>{data.users.toLocaleString("ru-RU")}</strong>
        </section>
        <section className="metric tmc-surface">
          <h2><Icon name="devices" size={25} />Устройства Compute</h2>
          <strong>{data.computers.toLocaleString("ru-RU")}</strong>
        </section>
      </div>}
  </>;
}

function Failure({ message }: { message: string }) {
  return <div className="stack">
    <p role="alert" className="error">{message}</p>
    <div><Button size="compact" variant="secondary" onClick={() => location.reload()}>Повторить</Button></div>
  </div>;
}

function App() {
  const [login, setLogin] = useState<string | null>();
  const [error, setError] = useState("");
  const [leaving, setLeaving] = useState(false);
  useEffect(() => {
    request<{ login: string }>("session").then(data => setLogin(data.login)).catch(error => {
      if (error instanceof ApiError && error.status === 401) setLogin(null);
      else setError(error.message);
    });
    const expire = () => setLogin(null);
    const restore = (event: PageTransitionEvent) => { if (event.persisted) location.reload(); };
    window.addEventListener("intra-expired", expire);
    window.addEventListener("pageshow", restore);
    return () => {
      window.removeEventListener("intra-expired", expire);
      window.removeEventListener("pageshow", restore);
    };
  }, []);

  async function logout() {
    setLeaving(true);
    try {
      await request("session", "DELETE");
      setLogin(null);
      setError("");
    } catch (error) {
      setError((error as Error).message);
    } finally {
      setLeaving(false);
    }
  }

  return <>
    <Header brand={{ href: "/", animation: { scrollTone: false, expandOnFocus: true, fitWordmarkToHeader: true, reactiveGaze: true } }}
      themeLabel="Переключить тему"
      actions={login && <div className="account"><span title={login}>{login}</span></div>}
      adjacent={login ? <SquareButton aria-label="Выйти" title="Выйти" onClick={logout} disabled={leaving}>
        <Icon name="logout" size={22} />
      </SquareButton> : undefined} />
    {login === undefined ? <main className="login tmc-surface">
      {error ? <Failure message={error} /> : <p role="status">Загрузка…</p>}
    </main> : !login ? <Login onLogin={name => { setLogin(name); setError(""); }} /> :
      <div className="shell tmc-shell">
        <aside className="sidebar">
          <p className="tmc-eyebrow">Intra</p>
          <nav aria-label="Разделы Intra">
            <a href="/" aria-current={!tariffs ? "page" : undefined}><Icon name="dashboard"/>Обзор</a>
            <a href="/tariffs" aria-current={tariffs ? "page" : undefined}><Icon name="tariffs"/>Тарифы</a>
          </nav>
        </aside>
        <main>
          {error && <p role="alert" className="error">{error}</p>}
          {tariffs ? <Tariffs /> : <Dashboard />}
        </main>
      </div>}
  </>;
}

createRoot(document.getElementById("root")!).render(
  <ThemeProvider initialTheme={document.documentElement.dataset.theme === "light" ? "light" : "dark"} preferenceSource="storage">
    <App />
  </ThemeProvider>
);
