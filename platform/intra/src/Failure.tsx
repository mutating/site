import { Button } from "@mutating/ui/react";

export function Failure({ message }: { message: string }) {
  return <div className="stack">
    <p role="alert" className="error">{message}</p>
    <div><Button size="compact" variant="secondary" onClick={() => location.reload()}>Повторить</Button></div>
  </div>;
}
