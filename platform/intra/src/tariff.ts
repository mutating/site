export const scalarKinds = {
  int: "Целое число",
  decimal: "Десятичное число",
  bool: "Да / нет",
};
export const kinds = { ...scalarKinds, variation: "Вариация" };
export type ScalarField = { name: string; kind: keyof typeof scalarKinds };
export type Option = { name: string; key: string };
export type Variation = { name: string; kind: "variation"; fields: ScalarField[] } & (
  | { mode: "fixed"; options: Option[]; default: string }
  | { mode: "free" }
);
export type Field = ScalarField | Variation;
export type VariationValue = {
  default: string;
  options: (Option & { values: Record<string, string | boolean> })[];
};
export type RecordInfo = { id: string; name: string; version: string };
export type Plan = RecordInfo & {
  published_at: string;
  values: Record<string, string | boolean | VariationValue>;
  users: number;
  accounts: number;
};
type GroupData = RecordInfo & { fields: Field[]; documents: number; plans: Plan[] };
export type Catalogue = { types: GroupData[]; accounts: number };
export type Group = GroupData & { label: string };
export type Editor =
  | { kind: "type"; group?: never }
  | { kind: "plan"; group: Group }
  | { kind: "delete"; group: Group; plan?: Plan };
export type OnSaved = (id: string, message: string) => void;

// Use a comparison key only for distinguishing labels. Keep the actual text
// intact, including joiners used by emoji and some writing systems.
function comparisonKey(text: string) {
  return text.normalize("NFKC").replace(/[\p{Default_Ignorable_Code_Point}\p{Cc}]/gu, "").trim().replace(/\s+/g, " ");
}

export function visibleName({ name }: { name: string }) {
  const label = name.trim().replace(/\s+/g, " ").normalize();
  return comparisonKey(label) ? label : "Без названия";
}

export function labelCatalogue(data: Catalogue) {
  const names = data.types.map(visibleName);
  const keys = names.map(comparisonKey);
  const counts = new Map<string, number>();
  for (const key of keys) counts.set(key, (counts.get(key) ?? 0) + 1);
  // Keep the identifier visible across selection and confirmation. Fall back
  // to full IDs if a literal name or another short ID would still collide.
  const labels = names.map((name, i) => counts.get(keys[i]) === 1 ? name : name + " · " + data.types[i].id.slice(-8));
  const unique = new Set(labels.map(comparisonKey)).size === labels.length;
  const types = data.types.map((type, i) => ({ ...type, label: unique ? labels[i] : names[i] + " · " + type.id }));
  return { ...data, types };
}

export function fieldLabels(fields: Field[]) {
  // Different stored keys can have identical labels after HTML collapses
  // whitespace. In that case number every field so a literal suffix such
  // as "· №1" in another name cannot collide with a generated label.
  const labels = fields.map(visibleName);
  if (new Set(labels.map(comparisonKey)).size === labels.length) return labels;
  return labels.map((label, i) => label + " · №" + (i + 1));
}

export function display(value: string | boolean) {
  return typeof value === "boolean" ? value ? "Да" : "Нет" : value;
}

export function utcOffset(date: Date) {
  const minutes = -date.getTimezoneOffset();
  const pad = (n: number) => String(n).padStart(2, "0");
  return "UTC" + (minutes < 0 ? "-" : "+") + pad(Math.floor(Math.abs(minutes) / 60)) + ":" + pad(Math.abs(minutes) % 60);
}

export function publication(date: string) {
  const instant = new Date(date);
  if (instant.getFullYear() < 1 || instant.getFullYear() > 9999) return date;
  const local = instant.toLocaleString("ru-RU", {
    day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit", second: "2-digit",
  });
  // The API can distinguish two publications within the same millisecond.
  return local + (date.match(/\.\d+/)?.[0] ?? "") + " " + utcOffset(instant);
}
