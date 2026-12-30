import { useEffect, useRef, useState } from "react";
import { Pagination } from "@mutating/ui/react";
import { request } from "./api";
import { Failure } from "./Failure";
import "./users.css";

type User = {
  id: string;
  first_name: string;
  last_name: string;
  nickname: string | null;
  email: string;
  created_at: string;
};
type UserPage = { total: number; page: number; page_size: number; items: User[] };
const date = new Intl.DateTimeFormat("ru-RU", { day: "numeric", month: "short", year: "numeric" });
const number = new Intl.NumberFormat("ru-RU").format;

function requestedPage() {
  const page = Number(new URLSearchParams(location.search).get("page"));
  return Number.isSafeInteger(page) && page > 0 ? page : 1;
}

function pageUrl(page: number) {
  return page === 1 ? "/users" : "/users?page=" + page;
}

function UserRow({ user }: { user: User }) {
  const name = [user.first_name, user.last_name].map(part => part.trim()).filter(Boolean);
  const initials = name.map(part => Array.from(part)[0]).join("").toUpperCase();
  return <tr>
    <th scope="row">
      <div className="user-profile">
        <span className="user-initials" aria-hidden="true">{initials || "—"}</span>
        <div>{name.join(" ") || "Без имени"}{user.nickname && <small>@{user.nickname}</small>}</div>
      </div>
    </th>
    <td>{user.email}</td>
    <td><span className="user-date-label" aria-hidden="true">Регистрация · </span>
      <time dateTime={user.created_at}>{date.format(new Date(user.created_at))}</time>
    </td>
  </tr>;
}

function Directory({ data, onPageChange }: { data: UserPage; onPageChange: ((page: number) => void) | null }) {
  if (!data.total) return <p className="empty">На платформе пока нет пользователей.</p>;
  const offset = (data.page - 1) * data.page_size;
  return <div className="user-directory tmc-surface">
    <table aria-label="Пользователи платформы" aria-busy={!onPageChange}>
      <thead><tr><th scope="col">Пользователь</th><th scope="col">Почта</th><th scope="col">Регистрация</th></tr></thead>
      <tbody>{data.items.map(user => <UserRow key={user.email} user={user} />)}</tbody>
    </table>
    <Pagination page={data.page} pages={Math.ceil(data.total / data.page_size)}
      onPageChange={onPageChange} formatNumber={number}
      range={onPageChange ? `${number(offset + 1)}–${number(offset + data.items.length)} из ${number(data.total)}` : "Загрузка…"}
      labels={{ navigation: "Страницы пользователей", previous: "Назад", next: "Далее", page: "Страница" }} />
  </div>;
}

export function Users() {
  const [page, setPage] = useState(requestedPage);
  const [data, setData] = useState<UserPage>();
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const heading = useRef<HTMLHeadingElement>(null);

  useEffect(() => {
    const restore = () => setPage(requestedPage());
    window.addEventListener("popstate", restore);
    return () => window.removeEventListener("popstate", restore);
  }, []);
  useEffect(() => {
    let active = true;
    setLoading(true);
    setError("");
    request<UserPage>("users?page=" + page).then(result => {
      if (!active) return;
      const url = pageUrl(result.page);
      if (location.pathname + location.search !== url) history.replaceState(null, "", url);
      setData(result);
    }).catch(error => {
      if (active) setError(error.message);
    }).finally(() => {
      if (active) setLoading(false);
    });
    return () => { active = false; };
  }, [page]);

  function changePage(next: number) {
    if (next === data?.page) return;
    history.pushState(null, "", pageUrl(next));
    setPage(next);
    heading.current?.focus();
  }

  return <>
    <div className="heading"><h1 ref={heading} tabIndex={-1}>Пользователи платформы</h1></div>
    {error ? <Failure message={error} /> : !data ? <p role="status">Загрузка…</p> :
      <Directory data={data} onPageChange={loading ? null : changePage} />}
  </>;
}
