export const kinds = {
  int: "Целое число",
  decimal: "Десятичное число",
  bool: "Да / нет",
};
export type Kind = keyof typeof kinds;
export type Field = { name: string; kind: Kind };
export type RecordInfo = { id: string; name: string; version: string };
export type Plan = RecordInfo & {
  published_at: string;
  values: Record<string, string | boolean>;
  users: number;
  accounts: number;
};
export type Group = RecordInfo & { fields: Field[]; documents: number; plans: Plan[] };
export type Catalogue = { types: Group[]; accounts: number };
export type Editor =
  | { kind: "type"; group?: Group }
  | { kind: "plan"; group: Group; plan?: Plan }
  | { kind: "delete"; group: Group; plan?: Plan };
export type OnSaved = (id: string, message: string) => void;

export function display(value: string | boolean) {
  return typeof value === "boolean" ? value ? "Да" : "Нет" : value;
}

export function publication(date: string) {
  return new Date(date).toLocaleString("ru-RU", {
    day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit", second: "2-digit",
  });
}
