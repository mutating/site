import { useEffect, useRef, useState, type SubmitEvent } from "react";
import { Button } from "@mutating/ui/react";
import { ApiError, request } from "./api";
import { Icon } from "./icons";
import { publication, utcOffset, visibleName, type Editor, type Group, type OnSaved, type Plan } from "./tariff";
import { TypeFields, PlanValues, schemaFields, planValues } from "./TariffFields";

function localTime(date: Date) {
  const pad = (n: number) => String(n).padStart(2, "0");
  const day = [String(date.getFullYear()).padStart(4, "0"), pad(date.getMonth() + 1), pad(date.getDate())];
  return day.join("-") + "T" + [date.getHours(), date.getMinutes(), date.getSeconds()].map(pad).join(":");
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

function publicationInstant(value: string, choice: string) {
  if (!value) return undefined;
  const options = publicationOptions(value);
  if (!options.length) {
    throw new Error("Такое местное время не существует. Проверьте дату и время публикации.");
  }
  if (options.length === 1 && !choice) return options[0].toISOString();
  if (options.some(date => date.toISOString() === choice)) return choice;
  throw new Error("Проверьте местное время и выберите смещение от UTC.");
}

function PlanFields({ group, accounts }: { group: Group; accounts: number }) {
  const [options, setOptions] = useState<Date[]>([]);
  const [offset, setOffset] = useState<number>();
  return <>
    <label>Публикация по местному времени
      <input type="datetime-local" name="publication" step="1"
        onChange={event => setOptions(publicationOptions(event.currentTarget.value))} />
      <span className="muted">Оставьте пустым, чтобы опубликовать сразу.</span>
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
    <PlanValues fields={group.fields} />
    {!group.plans.length && <div className="warning stack">
      <p>Первый тариф этого типа сразу назначится всем существующим счетам, даже при будущей дате публикации.</p>
      {accounts > 0 && <label className="check"><input type="checkbox" name="confirm" required />
        Подтверждаю назначение. Счетов — {accounts}</label>}
    </div>}
  </>;
}

function deleteBlock(group: Group, plan?: Plan) {
  if (plan) return plan.users + plan.accounts > 0 ? "Тариф назначен пользователям или счетам. Удаление недоступно." : "";
  return group.plans.length ? "Сначала удалите тарифы этого типа." : "";
}

function title(editor: Editor) {
  if (editor.kind === "delete") return editor.plan ? "Удалить тариф?" : "Удалить тип тарифа?";
  return editor.kind === "type" ? "Новый тип тарифа" : "Новый тариф";
}

export function TariffDialog({ editor, accounts, close, saved }: {
  editor: Editor; accounts: number; close: () => void; saved: OnSaved;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const alert = useRef<HTMLParagraphElement>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<Error>();
  const { group } = editor;
  const block = editor.kind === "delete" ? deleteBlock(editor.group, editor.plan) : "";
  const [creationKey] = useState(() => crypto.randomUUID());
  const stale = error instanceof ApiError && [404, 412].includes(error.status);
  useEffect(() => {
    if (error) alert.current?.focus();
  }, [error]);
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
      if (Array.from(name).length > 200) throw new Error("В названии должно быть не больше 200 символов.");
      if (editor.kind === "delete") {
        const target = editor.plan ?? editor.group;
        await request((editor.plan ? "plans/" : "types/") + target.id, "DELETE", undefined, target.version);
        saved(editor.plan ? editor.group.id : "", editor.plan ? "Тариф удалён" : "Тип удалён");
      } else if (editor.kind === "type") {
        const result = await request<{ id: string }>("types", "POST", { name, fields: schemaFields(form) }, undefined, creationKey);
        saved(result.id, "Тип создан");
      } else {
        const { group } = editor;
        const values = planValues(form, group.fields);
        const date = String(form.get("publication") ?? "");
        const published = publicationInstant(date, String(form.get("occurrence") ?? ""));
        await request("types/" + group.id + "/plans", "POST", {
          name, values, published_at: published,
          confirm_accounts: !group.plans.length && (accounts === 0 || form.has("confirm")) ? accounts : null,
        }, group.version, creationKey);
        saved(group.id, "Тариф создан");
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
        {group && <p className="muted">Тип тарифа · {group.label}</p>}
        <label>{editor.kind === "type" ? "Название типа" : "Название тарифа"}
          <input name="name" required />
        </label>
        {editor.kind === "type" ? <TypeFields /> : <PlanFields group={editor.group} accounts={accounts} />}
        <p className="muted">{editor.kind === "type" ? "После создания изменить тип нельзя." : "После создания изменить тариф нельзя."}</p>
      </fieldset>}
      {error && <p ref={alert} tabIndex={-1} className="error" role="alert">
        {error instanceof ApiError && error.status === 413
          ? "Размер данных превышает лимит Intra в 1 МиБ. Сократите данные и повторите отправку."
          : error.message}
      </p>}
      <div className="dialog-actions">
        <Button size="compact" variant="secondary" onClick={close} disabled={busy}>{block ? "Закрыть" : "Отмена"}</Button>
        {stale ? <Button size="compact" onClick={() => location.reload()}>Обновить</Button> :
          !block && <Button type="submit" size="compact" disabled={busy} className={editor.kind === "delete" ? "danger" : ""}>
            {busy ? "Сохранение…" : editor.kind === "delete" ? "Удалить" : "Создать"}
          </Button>}
      </div>
    </form>
  </dialog>;
}
