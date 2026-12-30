import { useEffect, useRef, useState, type SubmitEvent } from "react";
import { Button } from "@mutating/ui/react";
import { ApiError, request } from "./api";
import { Icon } from "./icons";
import { kinds, type Editor, type Field, type Group, type Kind, type OnSaved, type Plan } from "./tariff";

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
        <input value={field.name} required disabled={locked} placeholder="Например, Цена за час"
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

function localTime(plan?: Plan) {
  if (!plan) return "";
  const date = new Date(plan.published_at);
  return new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 19);
}

function PlanFields({ group, plan, accounts }: { group: Group; plan?: Plan; accounts: number }) {
  return <>
    <label>Публикация по местному времени
      <input type="datetime-local" name="publication" defaultValue={localTime(plan)} required={!!plan} step="1" />
      {!plan && <span className="muted">Оставьте пустым, чтобы опубликовать сразу.</span>}
    </label>
    {group.fields.map(({ name, kind }, index) => <label key={name}>
      <span>{name} <small>{kinds[kind]}</small></span>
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
    const name = String(form.get("name") ?? "").trim();
    setBusy(true);
    setError(undefined);
    try {
      if (editor.kind === "delete") {
        const target = editor.plan ?? editor.group;
        await request((editor.plan ? "plans/" : "types/") + target.id, "DELETE", undefined, target.version);
        saved(editor.plan ? editor.group.id : "", editor.plan ? "Тариф удалён" : "Тип удалён");
      } else if (editor.kind === "type") {
        const result = await request<{ id: string }>(group ? "types/" + group.id : "types",
          group ? "PUT" : "POST", { name, fields }, group?.version);
        saved(result.id, group ? "Тип обновлён" : "Тип создан");
      } else {
        const { group, plan } = editor;
        const values = Object.fromEntries(group.fields.map(({ name, kind }, index) => {
          const raw = String(form.get("field" + index) ?? "");
          if (!raw.trim()) throw new Error("Заполните поле «" + name + "».");
          return [name, kind === "bool" ? raw === "true" : raw];
        }));
        const date = String(form.get("publication") ?? "");
        // A datetime-local control omits fractional seconds. Leave an unchanged
        // timestamp out of the request to retain the original publication instant.
        const published = date && (!plan || new Date(date).getTime() !== new Date(localTime(plan)).getTime())
          ? new Date(date).toISOString() : undefined;
        await request(plan ? "plans/" + plan.id : "types/" + group.id + "/plans", plan ? "PUT" : "POST", {
          name, values, published_at: published,
          confirm_accounts: !group.plans.length && (accounts === 0 || form.has("confirm")) ? accounts : null,
          confirm_change: !!plan && form.has("confirm"),
        }, plan?.version ?? group.version);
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
        <h3>«{(editor.plan ?? editor.group).name}»</h3>
        <p className="muted">{block || "Это действие нельзя отменить."}</p>
        {!block && !editor.plan && editor.group.documents > 0 &&
          <p className="warning">Вместе с типом удалятся описания полей. Количество — {editor.group.documents}.</p>}
      </> : <>
        {editor.kind === "plan" && <p className="muted">Тип тарифа · {editor.group.name}</p>}
        <label>{editor.kind === "type" ? "Название типа" : "Название тарифа"}
          <input name="name" maxLength={200} defaultValue={row?.name} required />
        </label>
        {editor.kind === "type" ? <TypeFields fields={fields} change={setFields} locked={!!group?.plans.length} /> :
          <PlanFields group={editor.group} plan={editor.plan} accounts={accounts} />}
      </>}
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
