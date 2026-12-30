import { useEffect, useRef, useState, type SubmitEvent } from "react";
import { Button } from "@mutating/ui/react";
import { ApiError, request } from "./api";
import { Icon } from "./icons";
import { fieldLabels, kinds, publication, utcOffset, visibleName, type Editor, type Field, type Group, type Kind, type OnSaved, type Plan } from "./tariff";

function singleLine(name: string) {
  return name.replace(/\r\n?|\n/g, " ");
}

function TypeFields({ fields, locked, change }: {
  fields: Field[];
  locked: boolean;
  change: (fields: Field[]) => void;
}) {
  function update(index: number, next: Partial<Field>) {
    change(fields.map((field, i) => i === index ? { ...field, ...next } : field));
  }
  return <div className="field-list">
    <h3>Обязательные поля</h3>
    {locked && <p className="muted">У типа есть тарифы. Чтобы изменить состав полей, создайте новый тип.</p>}
    {fields.map((field, index) => <div key={index} className="field-line">
      <label>Название поля
        <input value={singleLine(field.name)} required disabled={locked} placeholder="Например, Цена за час"
          onChange={event => update(index, { name: event.target.value })} />
      </label>
      <label>Тип значения
        <select value={field.kind} disabled={locked}
          onChange={event => update(index, { kind: event.target.value as Kind })}>
          {Object.entries(kinds).map(([kind, label]) => <option key={kind} value={kind}>{label}</option>)}
        </select>
      </label>
      {!locked && <button type="button" className="icon-button remove" aria-label={"Удалить поле " + (index + 1)}
        onClick={() => change(fields.filter((_, i) => i !== index))}><Icon name="close" /></button>}
    </div>)}
    {!locked && <div><Button variant="secondary" size="compact" onClick={() => change([...fields, { name: "", kind: "int" }])}>
      <Icon name="plus" />Добавить поле
    </Button></div>}
  </div>;
}

function localTime(date: Date) {
  const pad = (n: number) => String(n).padStart(2, "0");
  const day = [String(date.getFullYear()).padStart(4, "0"), pad(date.getMonth() + 1), pad(date.getDate())];
  return day.join("-") + "T" + [date.getHours(), date.getMinutes(), date.getSeconds()].map(pad).join(":");
}

function initialPublication(plan?: Plan) {
  if (!plan) return "";
  const date = new Date(plan.published_at);
  return date.getFullYear() < 1 || date.getFullYear() > 9999 ? "" : localTime(date);
}

function publicationOptions(value: string) {
  const date = new Date(value);
  if (!Number.isFinite(date.getTime())) return [];
  const wallTime = value.length === 16 ? value + ":00" : value;
  // Try the offsets on both sides of a clock change, including half-hour shifts.
  const offsets = new Set([-1, 0, 1].map(days => new Date(date.getTime() + days * 86400000).getTimezoneOffset()));
  return [...offsets]
    .map(offset => new Date(date.getTime() + (offset - date.getTimezoneOffset()) * 60000))
    .filter(candidate => localTime(candidate) === wallTime)
    .sort((a, b) => a.getTime() - b.getTime());
}

function publicationInstant(value: string, choice: string, originalTime: string, plan?: Plan) {
  if (!value) return undefined;
  const wallTime = value.length === 16 ? value + ":00" : value;
  // Compare with the initial display even if the system time zone has changed.
  if (plan && originalTime === wallTime &&
    (!choice || Date.parse(choice) === Math.floor(Date.parse(plan.published_at) / 1000) * 1000)) return undefined;
  const options = publicationOptions(value);
  if (!options.length) {
    throw new Error("Такое местное время не существует. Проверьте дату и время публикации.");
  }
  if (options.length === 1 && !choice) return options[0].toISOString();
  if (options.some(date => date.toISOString() === choice)) return choice;
  throw new Error("Проверьте местное время и выберите смещение от UTC.");
}

function PlanFields({ group, plan, accounts, originalTime }: {
  group: Group; plan?: Plan; accounts: number; originalTime: string;
}) {
  const labels = fieldLabels(group.fields);
  const [options, setOptions] = useState(() => publicationOptions(originalTime));
  const [offset, setOffset] = useState(() => plan && new Date(plan.published_at).getTimezoneOffset());
  return <>
    {plan && <p className="muted">Сейчас указано <time dateTime={plan.published_at}>{publication(plan.published_at)}</time></p>}
    <label>Публикация по местному времени
      <input type="datetime-local" name="publication" defaultValue={originalTime} required={!!originalTime} step="1"
        onChange={event => setOptions(publicationOptions(event.currentTarget.value))} />
      {plan && !originalTime && <span className="muted">Оставьте пустым, чтобы сохранить дату публикации {plan.published_at}.</span>}
      {!plan && <span className="muted">Оставьте пустым, чтобы опубликовать сразу.</span>}
    </label>
    {options.length > 1 && <label>Время при переводе часов
      <select name="occurrence" required value={options.find(date => date.getTimezoneOffset() === offset)?.toISOString() ?? ""}
        onChange={event => setOffset(new Date(event.target.value).getTimezoneOffset())}>
        <option value="" disabled>Это время повторяется. Выберите один вариант</option>
        {options.map((date, i) => <option key={date.toISOString()} value={date.toISOString()}>
          {i === 0 ? "Первый раз" : "Второй раз"} ({utcOffset(date)})
        </option>)}
      </select>
    </label>}
    {group.fields.map(({ name, kind }, index) => <label key={name}>
      <span>{labels[index]} <small>{kinds[kind]}</small></span>
      {kind === "bool" ?
        <select name={"field" + index} defaultValue={String(plan?.values[name] ?? "")} required>
          <option value="" disabled>Выберите значение</option>
          <option value="true">Да</option>
          <option value="false">Нет</option>
        </select> :
        <input name={"field" + index} type="text" required inputMode={kind === "int" ? "numeric" : "decimal"}
          defaultValue={String(plan?.values[name] ?? "")} autoComplete="off" />}
    </label>)}
    {!group.plans.length && <div className="warning stack">
      <p>Первый тариф этого типа сразу назначится всем существующим счетам, даже при будущей дате публикации.</p>
      {accounts > 0 && <label className="check"><input type="checkbox" name="confirm" required />
        Подтверждаю назначение. Счетов — {accounts}</label>}
    </div>}
    {plan && plan.accounts + plan.users > 0 && <div className="warning stack">
      <p>Правки сразу затронут тех, кому назначен тариф. Счетов — {plan.accounts}, пользователей — {plan.users}.</p>
      <label className="check"><input type="checkbox" name="confirm" required />Подтверждаю изменение тарифа</label>
    </div>}
  </>;
}

function deleteBlock(group: Group, plan?: Plan) {
  if (plan) return plan.users + plan.accounts > 0 ? "Тариф назначен пользователям или счетам. Удаление недоступно." : "";
  return group.plans.length ? "Сначала удалите тарифы этого типа." : "";
}

function title(editor: Editor) {
  if (editor.kind === "delete") return editor.plan ? "Удалить тариф?" : "Удалить тип тарифа?";
  if (editor.kind === "type") return editor.group ? "Изменить тип тарифа" : "Новый тип тарифа";
  return editor.plan ? "Изменить тариф" : "Новый тариф";
}

export function TariffDialog({ editor, accounts, close, saved }: {
  editor: Editor; accounts: number; close: () => void; saved: OnSaved;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<Error>();
  const { group } = editor;
  const [fields, setFields] = useState(group?.fields ?? []);
  const block = editor.kind === "delete" ? deleteBlock(editor.group, editor.plan) : "";
  const row = editor.kind === "type" ? editor.group : editor.plan;
  const originalName = row && singleLine(row.name);
  const editedName = useRef(false);
  const [creationKey] = useState(() => editor.kind !== "delete" && !row ? crypto.randomUUID() : undefined);
  const [originalTime] = useState(() => initialPublication(editor.kind === "plan" ? editor.plan : undefined));
  const stale = error instanceof ApiError && [404, 412].includes(error.status);
  useEffect(() => {
    const node = dialog.current!;
    node.showModal();
    return () => node.close();
  }, []);

  async function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy || block || stale) return;
    const form = new FormData(event.currentTarget);
    const entered = String(form.get("name") ?? "");
    // Text inputs omit line breaks. Preserve the exact original on unrelated edits.
    const name = row && !editedName.current && entered === originalName ? row.name : entered.trim();
    setBusy(true);
    setError(undefined);
    try {
      if (Array.from(name).length > 200) throw new Error("В названии должно быть не больше 200 символов.");
      if (editor.kind === "delete") {
        const target = editor.plan ?? editor.group;
        await request((editor.plan ? "plans/" : "types/") + target.id, "DELETE", undefined, target.version);
        saved(editor.plan ? editor.group.id : "", editor.plan ? "Тариф удалён" : "Тип удалён");
      } else if (editor.kind === "type") {
        const result = await request<{ id: string }>(group ? "types/" + group.id : "types",
          group ? "PUT" : "POST", { name, fields }, group?.version, creationKey);
        saved(result.id, group ? "Тип обновлён" : "Тип создан");
      } else {
        const { group, plan } = editor;
        const values = Object.fromEntries(group.fields.map(({ name, kind }, index) => {
          const raw = String(form.get("field" + index) ?? "");
          if (!raw.trim()) throw new Error("Заполните поле «" + name + "».");
          return [name, kind === "bool" ? raw === "true" : raw];
        }));
        const date = String(form.get("publication") ?? "");
        const published = publicationInstant(date, String(form.get("occurrence") ?? ""), originalTime, plan);
        await request(plan ? "plans/" + plan.id : "types/" + group.id + "/plans", plan ? "PUT" : "POST", {
          name, values, published_at: published,
          confirm_accounts: !group.plans.length && (accounts === 0 || form.has("confirm")) ? accounts : null,
          confirm_change: !!plan && form.has("confirm"),
        }, plan?.version ?? group.version, creationKey);
        saved(group.id, plan ? "Тариф обновлён" : "Тариф создан");
      }
    } catch (error) {
      setError(error as Error);
    } finally {
      setBusy(false);
    }
  }

  return <dialog ref={dialog} aria-labelledby="dialog-title" onCancel={event => {
    event.preventDefault();
    if (!busy) close();
  }}>
    <form onSubmit={submit} className="stack">
      <div className="row">
        <h2 id="dialog-title">{title(editor)}</h2>
        <button type="button" aria-label="Закрыть окно" className="icon-button" onClick={close} disabled={busy}><Icon name="close" /></button>
      </div>
      {editor.kind === "delete" ? <>
        <h3>«{editor.plan ? visibleName(editor.plan) : editor.group.label}»</h3>
        {editor.plan && <p className="muted">Тип тарифа · {editor.group.label}</p>}
        {editor.plan && <p className="muted">Публикация <time dateTime={editor.plan.published_at}>{publication(editor.plan.published_at)}</time></p>}
        <p className="muted">{block || "Это действие нельзя отменить."}</p>
        {!block && !editor.plan && editor.group.documents > 0 &&
          <p className="warning">Вместе с типом удалятся описания полей. Количество — {editor.group.documents}.</p>}
      </> : <fieldset className="stack" disabled={busy || stale}>
        {group && (editor.kind === "plan" || group.label !== group.name) &&
          <p className="muted">Тип тарифа · {group.label}</p>}
        <label>{editor.kind === "type" ? "Название типа" : "Название тарифа"}
          <input name="name" defaultValue={originalName} required={!row || !!originalName?.trim()}
            placeholder={row && !originalName?.trim() ? "Без названия" : undefined}
            onInput={() => { editedName.current = true; }} />
        </label>
        {editor.kind === "type" ? <TypeFields fields={fields} change={setFields} locked={!!group?.plans.length} /> :
          <PlanFields group={editor.group} plan={editor.plan} accounts={accounts} originalTime={originalTime} />}
      </fieldset>}
      {error && <p className="error" role="alert">{error.message}</p>}
      <div className="dialog-actions">
        <Button size="compact" variant="secondary" onClick={close} disabled={busy}>{block ? "Закрыть" : "Отмена"}</Button>
        {stale ? <Button size="compact" onClick={() => location.reload()}>Обновить</Button> :
          !block && <Button type="submit" size="compact" disabled={busy} className={editor.kind === "delete" ? "danger" : ""}>
            {busy ? "Сохранение…" : editor.kind === "delete" ? "Удалить" : row ? "Сохранить" : "Создать"}
          </Button>}
      </div>
    </form>
  </dialog>;
}
