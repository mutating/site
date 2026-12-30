"""Enroll admins on a trusted workstation. Server operations go through Ansible."""

import argparse
import base64
import getpass
import json
import os
import secrets
import subprocess
import tempfile
from pathlib import Path

from intra_server.auth import LOGIN, PASSWORDS, Store, auth_path, authenticator

PLAYBOOK = Path(__file__).resolve().parents[2] / "infra/playbooks/intra-admin.yml"


def prepare_enrollment(login, directory):
    import qrcode
    from qrcode.image.svg import SvgPathFillImage

    password = getpass.getpass("Новый пароль Intra (от 15 до 256 символов): ")
    if not 15 <= len(password) <= 256 or not password.strip():
        raise SystemExit("Неверная длина или пустой пароль.")
    if password != getpass.getpass("Повторите пароль: "):
        raise SystemExit("Пароли не совпали.")
    seed = secrets.token_bytes(20)
    uri = authenticator(seed).get_provisioning_uri(login, "Intra")
    image = directory / "intra.svg"
    qrcode.make(uri, image_factory=SvgPathFillImage).save(str(image))
    print(f"Откройте локально {image.as_uri()} и сканируйте QR-код в приложении-аутентификаторе.")
    print("Дождитесь запроса кода в терминале.", flush=True)
    return {"hash": PASSWORDS.hash(password), "seed": base64.b64encode(seed).decode()}


def enroll_local(store, login, data):
    for attempt in range(3):
        if attempt:
            print("Код не подошёл. Дождитесь следующего кода для этого же QR.")
        code = getpass.getpass("Введите шестизначный код из приложения: ")
        if store.enroll(login, data["hash"], base64.b64decode(data["seed"]), code):
            return
    raise SystemExit("Учётная запись не изменена.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local", action="store_true", help="Only update the local development DB")
    parser.add_argument("action", choices=["set", "revoke"])
    parser.add_argument("login", type=str.lower)
    parser.add_argument("ansible", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    if not LOGIN.fullmatch(args.login):
        parser.error("Invalid login")
    if args.local == bool(args.ansible):
        parser.error("Specify either --local or inventory and connection arguments after --")
    os.umask(0o077)
    with tempfile.TemporaryDirectory(prefix="intra-") as tmp:
        directory = Path(tmp)
        data = prepare_enrollment(args.login, directory) if args.action == "set" else {}
        if args.local:
            store = Store(auth_path())
            if data:
                enroll_local(store, args.login, data)
            else:
                store.revoke(args.login)
        else:
            payload = directory / "enrollment.json"
            payload.write_text(json.dumps(data))
            subprocess.run(
                [
                    "ansible-playbook",
                    *args.ansible,
                    str(PLAYBOOK),
                    "-e",
                    json.dumps(
                        {
                            "intra_login": args.login,
                            "intra_action": args.action,
                            "intra_enrollment_file": str(payload),
                        }
                    ),
                ],
                check=True,
            )
            # Ansible also exits with status 0 when no host matched the play.
            if not payload.with_suffix(".json.applied").is_file():
                raise SystemExit(
                    "Ansible не подтвердил изменение учётной записи. Проверьте инвентарь и параметры запуска."
                )
    if data:
        print("Для входа дождитесь следующего кода в приложении.")


if __name__ == "__main__":
    main()
