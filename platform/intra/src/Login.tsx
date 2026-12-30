import { useState, type SubmitEvent } from "react";
import { Button } from "@mutating/ui/react";
import { request } from "./api";

export function Login({ onLogin }: { onLogin: (name: string) => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    const form = event.currentTarget;
    setBusy(true);
    setError("");
    try {
      const data = await request<{ login: string }>("login", "POST", Object.fromEntries(new FormData(form)));
      onLogin(data.login);
    } catch (error) {
      setError((error as Error).message);
      const code = form.elements.namedItem("code") as HTMLInputElement;
      code.value = "";
      code.focus();
    } finally {
      setBusy(false);
    }
  }
  return <main className="login tmc-surface stack">
    <p className="tmc-eyebrow">The Mutating Company</p>
    <h1>Вход в Intra</h1>
    <form className="stack" onSubmit={submit}>
      <label>Логин<input name="login" autoComplete="username" autoCapitalize="none" spellCheck={false} maxLength={100} required /></label>
      <label>Пароль<input name="password" type="password" autoComplete="current-password" maxLength={256} required /></label>
      <label>Код из приложения<input name="code" inputMode="numeric" pattern="[0-9]{6}" maxLength={6}
        autoComplete="one-time-code" placeholder="6 цифр" required /></label>
      {error && <p className="error" role="alert">{error}</p>}
      <Button type="submit" disabled={busy}>{busy ? "Проверяем…" : "Войти"}</Button>
    </form>
  </main>;
}
