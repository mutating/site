import { useRef, useState } from "react";
import { Button } from "@mutating/ui/react";
import { Icon } from "./icons";
import { fieldLabels, kinds, scalarKinds, type Field, type ScalarField, type Variation } from "./tariff";

// Row IDs are local to the form. Keeping them stable also preserves unsubmitted
// values when an option in the middle of a list is removed.
function useRows(count: number) {
  const next = useRef(count);
  const [rows, setRows] = useState(() => Array.from({ length: count }, (_, i) => i));
  function add() {
    setRows([...rows, next.current++]);
  }
  function remove(id: number) {
    setRows(rows.filter(row => row !== id));
  }
  return { rows, add, remove };
}

function Remove({ label, remove }: { label: string; remove: () => void }) {
  return <button type="button" aria-label={label} className="icon-button remove" onClick={remove}>
    <Icon name="close" />
  </button>;
}

function ScalarInput({ field, label, path }: { field: ScalarField; label: string; path: string }) {
  return <label>
    <span>{label} <small>{kinds[field.kind]}</small></span>
    {field.kind === "bool" ?
      <select name={path} defaultValue="" required>
        <option value="" disabled>Выберите значение</option>
        <option value="true">Да</option>
        <option value="false">Нет</option>
      </select> :
      <input name={path} type="text" required inputMode={field.kind === "int" ? "numeric" : "decimal"} autoComplete="off" />}
  </label>;
}

function Options({ path, planField }: { path: string; planField?: Variation }) {
  const fixed = planField?.mode === "fixed" ? planField : undefined;
  const { rows, add, remove } = useRows(fixed?.options.length ?? 1);
  const [selected, select] = useState(() => fixed ? fixed.options.findIndex(o => o.key === fixed.default) : 0);
  const labels = fieldLabels(planField?.fields ?? []);
  return <div className="option-list">
    {rows.map((id, index) => {
      const base = path + ".option" + id;
      const option = fixed?.options[index];
      return <fieldset key={id} className="option" aria-label={"Опция " + (index + 1)}>
        <input type="hidden" name={path + ".options"} value={id} />
        <div className="row">
          {option ? <p><strong>{option.name}</strong> <code>{option.key}</code></p> : <strong>Опция {index + 1}</strong>}
          {!fixed && rows.length > 1 && <Remove label={"Удалить опцию " + (index + 1)} remove={() => {
            if (selected === id) select(rows.find(row => row !== id)!);
            remove(id);
          }} />}
        </div>
        {!option && <div className="option-fields">
          <label>Название опции<input name={base + ".name"} required /></label>
          <label>Ключ опции<input name={base + ".key"} autoCapitalize="none" required pattern="[a-z0-9_]+"
            title="Строчные латинские буквы, цифры и подчёркивание" placeholder="Например, basic_1" /></label>
        </div>}
        {planField && <div className="option-fields">
          {planField.fields.map((field, i) =>
            <ScalarInput key={field.name} field={field} label={labels[i]} path={base + ".value" + i} />)}
        </div>}
        <label className="check"><input type="radio" required name={path + ".default"} value={id}
          checked={selected === id} onChange={() => select(id)} />
          По умолчанию{option && option.key === fixed?.default && <small>Выбор типа</small>}
        </label>
      </fieldset>;
    })}
    {!fixed && <div><Button variant="secondary" size="compact" onClick={add}><Icon name="plus" />Добавить опцию</Button></div>}
  </div>;
}

function TypeField({ path, nested, remove, index }: {
  path: string; nested: boolean; remove?: () => void; index: number;
}) {
  const [variation, setVariation] = useState(false);
  const [fixed, setFixed] = useState(true);
  return <div className={variation ? "variation stack" : undefined}>
    <div className="field-line">
      <label>{nested ? "Поле опции" : "Название поля"}
        <input name={path + ".name"} required placeholder={nested ? "Например, Цена" : "Например, Цена за час"} />
      </label>
      <label>{nested ? "Тип поля опции" : "Тип значения"}
        <select name={path + ".kind"} onChange={e => setVariation(e.target.value === "variation")}>
          {Object.entries(nested ? scalarKinds : kinds).map(([kind, label]) => <option key={kind} value={kind}>{label}</option>)}
        </select>
      </label>
      {remove && <Remove label={(nested ? "Удалить поле опции " : "Удалить поле ") + (index + 1)} remove={remove} />}
    </div>
    {variation && <>
      <label>Вид вариации
        <select name={path + ".mode"} value={fixed ? "fixed" : "free"} onChange={e => setFixed(e.target.value === "fixed")}>
          <option value="fixed">Фиксированная</option>
          <option value="free">Свободная</option>
        </select>
      </label>
      <p className="muted">{fixed ? "Опции общие для всех тарифов. В тарифе можно выбрать другую опцию по умолчанию."
        : "Опции и выбор по умолчанию задаются в каждом тарифе."}</p>
      <TypeFields path={path} />
      {fixed && <Options path={path} />}
    </>}
  </div>;
}

export function TypeFields({ path = "" }: { path?: string }) {
  const nested = path !== "";
  const { rows, add, remove } = useRows(nested ? 1 : 0);
  return <div className="field-list">
    <h3>{nested ? "Общие поля опций" : "Обязательные поля"}</h3>
    {rows.map((id, index) => {
      const base = path + ".field" + id;
      return <div key={id}>
        <input type="hidden" name={path + ".fields"} value={base} />
        <TypeField path={base} nested={nested} index={index}
          remove={nested && rows.length === 1 ? undefined : () => remove(id)} />
      </div>;
    })}
    <div><Button variant="secondary" size="compact" onClick={add}><Icon name="plus" />
      {nested ? "Добавить поле опции" : "Добавить поле"}
    </Button></div>
  </div>;
}

export function PlanValues({ fields }: { fields: Field[] }) {
  const labels = fieldLabels(fields);
  return fields.map((field, i) => field.kind === "variation" ?
    <fieldset className="variation stack" key={field.name} aria-label={labels[i]}>
      <div><h3>{labels[i]}</h3><p className="muted">{field.mode === "fixed" ? "Фиксированная" : "Свободная"} вариация</p></div>
      <Options path={"field" + i} planField={field} />
    </fieldset> :
    <ScalarInput key={field.name} field={field} path={"field" + i} label={labels[i]} />);
}

function required(form: FormData, name: string) {
  const value = String(form.get(name) ?? "").trim();
  if (!value) throw new Error("Заполните все названия, ключи и значения полей.");
  return value;
}

function scalar(form: FormData, path: string, field: ScalarField) {
  const raw = required(form, path);
  return field.kind === "bool" ? raw === "true" : raw;
}

function options(form: FormData, path: string, planField?: Variation) {
  const ids = form.getAll(path + ".options");
  const entries = ids.map((id, index) => {
    const base = path + ".option" + id;
    const identity = planField?.mode === "fixed" ? { key: planField.options[index].key } :
      { name: required(form, base + ".name"), key: required(form, base + ".key") };
    if (!planField) return identity;
    // The immutable type supplies the names and order once for all options.
    const values = planField.fields.map((field, i) => scalar(form, base + ".value" + i, field));
    return { ...identity, values };
  });
  if (new Set(entries.map(item => item.key)).size !== entries.length) {
    throw new Error("У каждой опции в вариации должен быть уникальный ключ.");
  }
  const selected = entries[ids.indexOf(required(form, path + ".default"))].key;
  return planField?.mode === "fixed" && selected === planField.default ?
    { options: entries } : { options: entries, default: selected };
}

export function schemaFields(form: FormData, path = ""): object[] {
  const fields = form.getAll(path + ".fields").map(String).map(base => {
    const name = required(form, base + ".name");
    const kind = required(form, base + ".kind");
    if (kind !== "variation") return { name, kind };
    const mode = required(form, base + ".mode");
    return { name, kind, mode, fields: schemaFields(form, base), ...(mode === "fixed" ? options(form, base) : {}) };
  });
  if (new Set(fields.map(field => field.name)).size !== fields.length) throw new Error("Названия полей не должны повторяться.");
  return fields;
}

export function planValues(form: FormData, fields: Field[]) {
  return Object.fromEntries(fields.map((field, i) => {
    const path = "field" + i;
    return [field.name, field.kind === "variation" ? options(form, path, field) : scalar(form, path, field)];
  }));
}
