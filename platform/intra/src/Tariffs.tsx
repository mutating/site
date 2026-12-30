import { useEffect, useState } from "react";
import { Button } from "@mutating/ui/react";
import { request } from "./api";
import { Icon } from "./icons";
import { display, kinds, publication, type Catalogue, type Editor, type Group, type Plan } from "./tariff";
import { TariffDialog } from "./TariffDialog";
import "./tariffs.css";

type Open = (editor: Editor) => void;

function Actions({ group, plan, open }: { group: Group; plan?: Plan; open: Open }) {
  const label = plan ? "тариф «" + plan.name + "»" : "тип «" + group.name + "»";
  return <div className="actions">
    <button className="icon-button" title="Изменить" aria-label={"Изменить " + label}
      onClick={() => open(plan ? { kind: "plan", group, plan } : { kind: "type", group })}>
      <Icon name="edit" />
    </button>
    <button className="icon-button remove" title="Удалить" aria-label={"Удалить " + label}
      onClick={() => open({ kind: "delete", group, plan })}>
      <Icon name="delete" />
    </button>
  </div>;
}

function Detail({ group, open }: { group: Group; open: Open }) {
  return <section className="detail stack" aria-label="Тарифы выбранного типа">
    <div className="tmc-surface block stack">
      <div className="row">
        <div>
          <p className="tmc-eyebrow">Тип тарифа</p>
          <h2>{group.name}</h2>
        </div>
        <Actions group={group} open={open} />
      </div>
      {group.fields.length ? <dl className="values">
        {group.fields.map(field => <div key={field.name}><dt>{field.name}</dt><dd>{kinds[field.kind]}</dd></div>)}
      </dl> : <p className="muted">Нет дополнительных полей</p>}
    </div>
    <div className="row toolbar">
      <h2>Тарифы <span className="count">{group.plans.length}</span></h2>
      <Button size="compact" onClick={() => open({ kind: "plan", group })}><Icon name="plus"/>Новый тариф</Button>
    </div>
    {group.plans.length === 0 && <p className="empty">У этого типа пока нет тарифов.</p>}
    {group.plans.map(plan => <article key={plan.id} className="tmc-surface block stack">
      <div className="row">
        <div>
          <h3>{plan.name}</h3>
          <p className="muted">Публикация <time dateTime={plan.published_at}>{publication(plan.published_at)}</time></p>
        </div>
        <Actions group={group} plan={plan} open={open} />
      </div>
      {group.fields.length > 0 && <dl className="values">
        {group.fields.map(field => <div key={field.name}>
          <dt>{field.name}</dt><dd>{display(plan.values[field.name])}</dd>
        </div>)}
      </dl>}
      <div className="usage muted"><span>Счетов · {plan.accounts}</span><span>Пользователей · {plan.users}</span></div>
    </article>)}
  </section>;
}

export function Tariffs() {
  const [data, setData] = useState<Catalogue>();
  const [id, setId] = useState(new URLSearchParams(location.search).get("type"));
  const [editor, setEditor] = useState<Editor>();
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");

  function load() {
    setError("");
    setData(undefined);
    request<Catalogue>("tariffs").then(setData).catch(error => setError(error.message));
  }
  useEffect(load, []);
  const group = data?.types.find(item => item.id === id) ?? data?.types[0];

  function select(key: string) {
    setId(key);
    history.replaceState(null, "", key ? "/tariffs?type=" + key : "/tariffs");
    setMessage("");
  }
  function saved(key: string, note: string) {
    setEditor(undefined);
    select(key);
    setMessage(note);
    load();
  }
  const add = <Button size="compact" onClick={() => setEditor({ kind: "type" })}>
    <Icon name="plus" />Новый тип
  </Button>;
  return <>
    <div className="heading"><h1>Тарифы</h1>{!!data?.types.length && add}</div>
    {error && <div className="stack">
      <p className="error" role="alert">{error}</p>
      <div><Button size="compact" onClick={load}>Обновить</Button></div>
    </div>}
    {message && <p className="notice" role="status">{message}</p>}
    {!data && !error && <p className="muted">Загрузка…</p>}
    {data && (group ? <div className="catalogue">
      <nav className="groups" aria-label="Типы тарифов">
        <p className="tmc-eyebrow">Типы тарифов</p>
        {data.types.map(item => <button key={item.id} aria-pressed={item.id === group.id}
          onClick={() => select(item.id)}>
          <span>{item.name}</span><span className="count">{item.plans.length}</span>
        </button>)}
      </nav>
      <label className="mobile-groups">Тип тарифа
        <select value={group.id} onChange={event => select(event.target.value)}>
          {data.types.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
        </select>
      </label>
      <Detail group={group} open={setEditor} />
    </div> : <section className="start tmc-surface stack">
      <Icon name="tariffs" size={35} />
      <h2>Создайте первый тип тарифа</h2>
      <p className="muted">Задайте общие поля для тарифов. Для каждого тарифа укажите свои значения.</p>
      {add}
    </section>)}
    {editor && data && <TariffDialog editor={editor} accounts={data.accounts}
      close={() => setEditor(undefined)} saved={saved} />}
  </>;
}
