import { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { Header, SquareButton, ThemeProvider } from "@mutating/ui/react";
import "@mutating/ui/styles.css";
import "./shell.css";
import { ApiError, request, trackLogin } from "./api";
import { Failure } from "./Failure";
import { Icon } from "./icons";
import { Tariffs } from "./Tariffs";
import { Users } from "./Users";
import { Login } from "./Login";

type Metrics = { users: number; computers: number };
const sections = [
  { href: "/", title: "Обзор", icon: "dashboard", component: Dashboard },
  { href: "/users", title: "Пользователи", icon: "users", component: Users },
  { href: "/tariffs", title: "Тарифы", icon: "tariffs", component: Tariffs },
] as const;
const current = sections.find(section => section.href === location.pathname) ?? sections[0];
const Page = current.component;
document.title = current.title + " — Intra";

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
        <a className="metric tmc-surface" href="/users">
          <h2><Icon name="users" size={25} />Пользователи платформы<Icon name="chevron" /></h2>
          <strong>{data.users.toLocaleString("ru-RU")}</strong>
        </a>
        <section className="metric tmc-surface">
          <h2><Icon name="devices" size={25} />Устройства Compute</h2>
          <strong>{data.computers.toLocaleString("ru-RU")}</strong>
        </section>
      </div>}
  </>;
}

function App() {
  const [login, showLogin] = useState<string | null>();
  const [error, setError] = useState("");
  const [leaving, setLeaving] = useState(false);
  function setLogin(name: string | null, notify = false) {
    trackLogin(name, notify);
    showLogin(name);
  }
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
      setLogin(null, true);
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
    {leaving ? <main className="login tmc-surface"><p role="status">Выходим…</p></main> :
      login === undefined ? <main className="login tmc-surface">
      {error ? <Failure message={error} /> : <p role="status">Загрузка…</p>}
    </main> : !login ? <Login onLogin={name => { setLogin(name, true); setError(""); }} /> :
      <div className="shell tmc-shell">
        <aside className="sidebar">
          <p className="tmc-eyebrow">Intra</p>
          <nav aria-label="Разделы Intra">
            {sections.map(section => <a key={section.href} href={section.href}
              aria-current={section === current ? "page" : undefined}>
              <Icon name={section.icon} />{section.title}
            </a>)}
          </nav>
        </aside>
        <main>
          {error && <p role="alert" className="error">{error}</p>}
          <Page />
        </main>
      </div>}
  </>;
}

createRoot(document.getElementById("root")!).render(
  <ThemeProvider initialTheme={document.documentElement.dataset.theme === "light" ? "light" : "dark"} preferenceSource="storage">
    <App />
  </ThemeProvider>
);
