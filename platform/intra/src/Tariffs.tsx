import { useEffect, useState } from "react";
import { Button } from "@mutating/ui/react";
import { ApiError, request } from "./api";
import { Icon } from "./icons";
import { display, fieldLabels, kinds, labelCatalogue, publication, visibleName, type Catalogue, type Editor, type Group, type Plan } from "./tariff";
import { TariffDialog } from "./TariffDialog";
import "./tariffs.css";

type Open = (editor: Editor) => void;

function Actions({ group, plan, open }: { group: Group; plan?: Plan; open: Open }) {
  const label = plan ? "тариф «" + visibleName(plan) + "»" : "тип «" + group.label + "»";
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
  const labels = fieldLabels(group.fields);
  return <section className="detail stack" aria-label="Тарифы выбранного типа">
    <div className="tmc-surface block stack">
      <div className="row">
        <div>
          <p className="tmc-eyebrow">Тип тарифа</p>
          <h2>{group.label}</h2>
        </div>
        <Actions group={group} open={open} />
      </div>
      {group.fields.length ? <dl className="values">
        {group.fields.map((field, i) => <div key={field.name}><dt>{labels[i]}</dt><dd>{kinds[field.kind]}</dd></div>)}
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
          <h3>{visibleName(plan)}</h3>
          <p className="muted">Публикация <time dateTime={plan.published_at}>{publication(plan.published_at)}</time></p>
        </div>
        <Actions group={group} plan={plan} open={open} />
      </div>
      {group.fields.length > 0 && <dl className="values">
        {group.fields.map((field, i) => <div key={field.name}>
          <dt>{labels[i]}</dt><dd>{display(plan.values[field.name])}</dd>
        </div>)}
      </dl>}
      <div className="usage muted"><span>Счетов · {plan.accounts}</span><span>Пользователей · {plan.users}</span></div>
    </article>)}
  </section>;
}

export function Tariffs() {
  const [data, setData] = useState<ReturnType<typeof labelCatalogue>>();
  const [id, setId] = useState(new URLSearchParams(location.search).get("type"));
  const [editor, setEditor] = useState<Editor>();
  const [error, setError] = useState<Error>();
  const [message, setMessage] = useState("");

  function load() {
    setError(undefined);
    setData(undefined);
    request<Catalogue>("tariffs").then(labelCatalogue).then(setData).catch(setError);
  }
  function retry() {
    // A different administrator may now own this browser's session.
    if (error instanceof ApiError && error.status === 412) location.reload();
    else load();
  }
  useEffect(load, []);
  const group = id ? data?.types.find(item => item.id === id) : data?.types[0];
  const missing = Boolean(id && data && !group);
  useEffect(() => {
    if (missing) history.replaceState(null, "", "/tariffs");
  }, [missing]);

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
  function open(next: Editor) {
    // Keep the identity even if the initially selected type is deleted elsewhere.
    if (next.group && !id) select(next.group.id);
    setEditor(next);
  }
  const add = <Button size="compact" onClick={() => setEditor({ kind: "type" })}>
    <Icon name="plus" />Новый тип
  </Button>;
  return <>
    <div className="heading"><h1>Тарифы</h1>{!!data?.types.length && add}</div>
    {error && <div className="stack">
      <p className="error" role="alert">{error.message}</p>
      <div><Button size="compact" onClick={retry}>Обновить</Button></div>
    </div>}
    {message && <p className="notice" role="status">{message}</p>}
    {!data && !error && <p className="muted">Загрузка…</p>}
    {missing && <p role="alert" className="error">Тип тарифа больше недоступен. Выберите другой тип или создайте новый.</p>}
    {data && (data.types.length ? <div className="catalogue">
      <nav className="groups" aria-label="Типы тарифов">
        <p className="tmc-eyebrow">Типы тарифов</p>
        {data.types.map(item => <button key={item.id} aria-pressed={item.id === group?.id}
          onClick={() => select(item.id)}>
          <span>{item.label}</span><span className="count">{item.plans.length}</span>
        </button>)}
      </nav>
      <label className="mobile-groups">Тип тарифа
        <select value={group?.id ?? ""} onChange={event => select(event.target.value)}>
          {!group && <option value="" disabled>Выберите тип</option>}
          {data.types.map(item => <option key={item.id} value={item.id}>{item.label}</option>)}
        </select>
      </label>
      {group && <Detail group={group} open={open} />}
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
