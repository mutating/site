"""Public documentation reflects the actual credentials, headers and file formats."""

from pathlib import Path

import pytest
from anyio import Path as AsyncPath

pytestmark = pytest.mark.anyio
ROOT = Path(__file__).resolve().parents[4]


def test_deployment_runbook_retains_rollback_and_operations():
    """Keep operational instructions discoverable when the Power Cell rollout changes.

    Check section headings and their operational entry points so removing a
    neighboring section cannot silently drop backup, recovery or CI guidance.
    """
    path = Path(__file__).resolve().parents[4] / "docs/deployment.md"
    runbook = path.read_text()
    sections = {
        "Первичная настройка сервера": "infra/playbooks/setup-platform.yml",
        "CI и SSH-секреты": "deploy/known_hosts",
        "Что происходит при обновлении": "/var/lib/throng/backups/",
        "Данные и управление": "/var/lib/throng/throng.db",
        "Диагностика публичного доступа": "infra/playbooks/diagnose-server-access.yml",
        "GitHub App через Ansible": "infra/playbooks/setup-github-actions.yml",
        "Обновление Power Cell": "powercell.connection.v2",
    }
    for title, entry_point in sections.items():
        _, heading, section = runbook.partition(f"\n## {title}\n")
        assert heading, f"Missing deployment section: {title}"
        assert entry_point in section.split("\n## ", 1)[0], f"{title} must name {entry_point}"


def test_powercell_guides_document_the_live_setup_and_session_policy():
    """Keep the local setup usable and document the policy required before allocating work."""
    platform = Path(__file__).resolve().parents[4] / "platform"
    local_setup = (platform / "web/README.md").read_text().split("npm run dev", 1)[1]
    local_setup = local_setup.split("npm run build", 1)[0]
    assert "http://127.0.0.1:8000/v1" in local_setup and "throng-api serve" in local_setup
    assert "ACME" not in local_setup and "`0009`" not in local_setup

    protocol = (platform / "api/docs/agent-protocol.md").read_text()
    task_types = protocol.split("## Task types", 1)[1].split("\n## ", 1)[0]
    for term in (
        "accepting_work",
        "image_families",
        "ghcr.io/actions/actions-runner",
        "network_enabled",
    ):
        assert f"`{term}`" in task_types


def test_receipt_guide_limits_original_key_requirement_to_powercell():
    """Keep receipt instructions usable after ordinary worker key rotation."""
    path = Path(__file__).resolve().parents[4] / "platform/api/docs/network-recovery.md"
    text = " ".join(path.read_text().split())
    assert "current bearer for the same computer" in text
    assert "Power Cell uses the bearer that originally received the task" in text


def test_powercell_guide_documents_replay_and_reconnection():
    """Explain valid replay and distinguish binding revision from inventory identity."""
    path = Path(__file__).resolve().parents[4] / "platform/api/docs/powercell.md"
    guide = path.read_text()
    rollout = " ".join(guide.rsplit("\n## ", 1)[1].split())
    assert "powercell.connection.v2" in rollout
    assert "revision `0040`" in rollout
    assert "using the same installation UUID" in rollout
    content = " ".join(guide.split())
    assert "A retry with the same account, key and original revision" in content
    assert "The app checks for a connection marker before signing in" in content
    assert "`powercell.connection.v2` before registration" in content
    assert "`DELETE /v1/computers/{computer_id}` removes the current inventory entry" in content
    assert "Owner unbind targets a specific connection revision" in content


def powercell_rollout():
    """Read the rollout instructions shared by the migration documentation tests."""
    runbook = (ROOT / "docs/deployment.md").read_text()
    return " ".join(runbook.split("## Обновление Power Cell", 1)[1].split("## CI", 1)[0].split())


def test_powercell_rollout_explains_which_computers_and_ci_routes_need_attention():
    """Limit reconnection to a binding already using its installation UUID and revision.

    An older Mac needs a clean profile before setup. Local removal retains
    receipts, and unresolved CI selections need an administrator choice.
    """
    rollout = powercell_rollout()
    assert "миграция `0040` применена" in rollout
    assert "миграция `0033` следует за опубликованной ревизией `0029`" in rollout
    assert "сохранённая привязка уже использует установочный UUID как ID компьютера" in rollout
    assert "поддерживаемую ревизию подключения" in rollout
    assert "переподключите к прежним пулам" in rollout
    assert "Для остальных Mac требуется чистый профиль перед установкой" in rollout
    assert "Локальное удаление сохраняет защищённые квитанции" in rollout
    assert "инструкции `docs/install-ru.txt` из репозитория `mac_agent`" in rollout
    assert "заново выберите компьютер в ограниченном CI-маршруте" in rollout


def test_benchmark_history_guide_limits_results_to_the_current_binding():
    """Describe run identity and both list modes after a Power Cell reconnect."""
    guide = " ".join((ROOT / "platform/api/README.md").read_text().split())
    assert "в рамках текущей привязки Power Cell" in guide
    assert "`latest_only=false` — все сохранённые запуски текущей привязки" in guide
    assert "прогоны прежней привязки сохраняются в архиве" in guide
    assert "`0033`" in guide


def test_powercell_origin_guide_distinguishes_routing_and_credential_cleanup():
    """The rollout updates release tooling and routing before the cleanup command."""
    rollout = powercell_rollout()
    assert "[настройку платформы](#первичная-настройка-сервера)" in rollout
    assert "`/etc/nginx/sites-available/throng`" in rollout
    assert "обновите установленные инструменты деплоя" in rollout
    assert (
        "[update-deployment-tools.yml](../infra/playbooks/update-deployment-tools.yml)" in rollout
    )
    assert "--tags origin-credentials" in rollout
    assert "THRONG_ENROLLMENT_SECRET" not in rollout
    assert ".enrollment-secret" not in rollout


async def test_capacity_documents_required_powercell_inventory_and_receipt(client):
    """Publish the Power Cell inventory rule and revision receipt without changing the generic worker schema."""
    path = AsyncPath(ROOT / "platform/api/docs/agent-protocol.md")
    guide = " ".join((await path.read_text()).split())
    assert "Power Cell requires `image_families` on every report" in guide
    assert "Send `[]` when no image families are available" in guide
    assert "the submitted `revision` and `accepted: true`" in guide

    schema = (await client.get("/openapi.json")).json()
    capacity = schema["components"]["schemas"]["Capacity"]
    assert "image_families" not in capacity["required"]
    inventory = capacity["properties"]["image_families"]["description"]
    assert "Required for Power Cell" in inventory and "empty list" in inventory


async def test_docs_and_redoc_are_public_and_link_to_the_live_schema(client):
    """Both documentation UIs and their OpenAPI schema are available without authentication."""
    for path in ["/docs", "/redoc"]:
        response = await client.get(path)
        assert response.status_code == 200
        assert "/openapi.json" in response.text
    response = await client.get("/openapi.json")
    assert response.status_code == 200
    assert response.json()["info"]["title"] == "Throng API"


async def test_public_api_uses_v1_without_an_api_prefix(client):
    """Publish user routes at /v1 and reject the retired /api/v1 prefix."""
    schema = (await client.get("/openapi.json")).json()
    assert "/v1/users" in schema["paths"]
    assert not any(path.startswith("/api/") for path in schema["paths"])
    assert (await client.get("/v1/agent-capabilities")).status_code == 200
    assert (await client.get("/api/v1/agent-capabilities")).status_code == 404


async def test_openapi_security_matches_public_and_protected_operations(client):
    """Document both sources of worker keys and the original session required for receipts."""
    schema = (await client.get("/openapi.json")).json()
    description = schema["info"]["description"]
    assert "Для операций активной сессии передавайте `X-Agent-Session`" in description
    assert "UUID исходной сессии задания" in description
    public = {
        ("/v1/users", "post"),
        ("/v1/auth/login", "post"),
        ("/v1/auth/session", "post"),
        ("/v1/auth/session", "delete"),
        ("/health/live", "get"),
        ("/v1/agent-capabilities", "get"),
        ("/v1/connected-computers/browser", "get"),
        ("/v1/registration/browser", "get"),
        ("/v1/github/oauth/callback", "get"),
        ("/v1/github/installations/callback", "get"),
        ("/v1/github/webhook", "post"),
        ("/health/ready", "get"),
    }
    for path, operations in schema["paths"].items():
        for method, operation in operations.items():
            if path.startswith("/v1/github/ci/"):
                assert operation["security"] == [{"GitHubActionsOIDC": []}]
            elif (path, method) in public:
                assert not operation.get("security"), (path, method)
            else:
                expected = (
                    [{"AgentCredential": []}]
                    if path.startswith("/agent/")
                    else [{"AccessToken": []}, {"BrowserSession": []}]
                )
                assert operation["security"] == expected, (path, method)
            headers = {
                item["name"]: item
                for item in operation.get("parameters", [])
                if item["in"] == "header"
            }
            if path.startswith("/agent/") and path not in {
                "/agent/v1/session",
                "/agent/v1/unbind",
                "/agent/v1/diagnostics/{diagnostic_id}",
                "/agent/v1/benchmark-results",
            }:
                assert headers["X-Agent-Session"]["required"] is True
                assert headers["X-Agent-Session"]["schema"]["format"] == "uuid"
                if path == "/agent/v1/tasks/{task_id}/receipt":
                    assert "original session" in headers["X-Agent-Session"]["description"]
            else:
                assert "X-Agent-Session" not in headers
    for scheme in ["AccessToken", "AgentCredential"]:
        assert schema["components"]["securitySchemes"][scheme]["type"] == "http"
        assert schema["components"]["securitySchemes"][scheme]["scheme"] == "bearer"
    agent_description = schema["components"]["securitySchemes"]["AgentCredential"]["description"]
    assert "Power Cell" in agent_description
    assert "PUT /v1/computers/{computer_id}/connection" in agent_description
    assert "POST /v1/computers/{computer_id}/credentials" in agent_description
    assert schema["components"]["securitySchemes"]["BrowserSession"] == {
        "type": "apiKey",
        "in": "cookie",
        "name": "tmc_session",
        "description": "Host-only HttpOnly cookie issued by POST /v1/auth/session.",
    }


async def test_openapi_includes_every_required_crud_and_execution_operation(client):
    """Publish inventory, execution and UUID connection routes while retiring device enrollment."""
    paths = (await client.get("/openapi.json")).json()["paths"]
    resources = {
        "users": "user_id",
        "companies": "company_id",
        "memberships": "membership_id",
        "computers": "computer_id",
        "computer-ownerships": "ownership_id",
        "access-tokens": "token_id",
        "token-ownerships": "ownership_id",
        "resource-types": "type_id",
        "benchmark-results": "result_id",
    }
    for resource, identifier in resources.items():
        assert {"get", "post"} <= paths[f"/v1/{resource}"].keys()
        assert {"get", "patch", "delete"} <= paths[f"/v1/{resource}/{{{identifier}}}"].keys()
    for path in [
        "/v1/isolates",
        "/v1/isolates/{isolate_id}/commands",
        "/v1/commands/statuses",
        "/v1/commands/results",
        "/v1/commands/cancel",
    ]:
        assert "post" in paths[path]
    assert "get" in paths["/v1/connected-computers"]
    assert "patch" in paths["/v1/connected-computers/{computer_id}/pool"]
    assert "post" in paths["/v1/connected-computers/{computer_id}/pool/reconcile"]
    # Only UUID connections and current pool management belong in the live
    # contract. The old device transfer cannot be resumed after its migration.
    assert not any(path.startswith(("/v1/agent-enrollments", "/acme/")) for path in paths)
    assert "/v1/connected-computers/{computer_id}/recovery" not in paths
    assert "/agent/v1/connection/confirm" not in paths
    assert {"get", "put", "delete"} <= paths["/v1/computers/{computer_id}/connection"].keys()


async def test_resource_contract_describes_inventory_reports_and_server_managed_reservations(
    client,
):
    """OpenAPI publishes all resource/report routes and separates writable capacity from server-owned occupancy and privilege fields."""
    schema = (await client.get("/openapi.json")).json()
    paths = schema["paths"]
    assert {"get", "post"} <= paths["/v1/computers/{computer_id}/resources"].keys()
    assert {"get", "patch", "delete"} <= paths["/v1/computer-resources/{resource_id}"].keys()
    for owner, identifier in [("users", "user_id"), ("companies", "company_id")]:
        assert "get" in paths[f"/v1/{owner}/{{{identifier}}}/resources/summary"]
        operation = paths[f"/v1/{owner}/{{{identifier}}}/resources/history"]["get"]
        parameters = {item["name"]: item for item in operation["parameters"]}
        assert parameters["from"]["required"] and parameters["to"]["required"]
        assert {
            "snapshot_revision",
            "after_revision",
            "resource_type_id",
            "limit",
        } <= parameters.keys()
    assert "get" in paths["/v1/computer-resources/{resource_id}/history"]
    models = schema["components"]["schemas"]
    assert set(models["ComputerResourceUpdate"]["properties"]) == {
        "total",
        "expected_version",
    }
    assert {"total", "occupied", "free", "resource_type", "version"} <= models["ComputerResource"][
        "properties"
    ].keys()
    assert "is_system_admin" not in models["UserCreate"]["properties"]
    assert "is_system_admin" not in models["UserUpdate"]["properties"]
    assert "system-admin" in schema["info"]["description"]


async def test_documented_binary_uploads_match_real_file_transfers(
    client, api, agent_api, artifact, run_task
):
    """Swagger describes raw binary uploads and downloads, matching the bytes transferred by both APIs."""
    paths = (await client.get("/openapi.json")).json()["paths"]
    for path, method in [
        ("/v1/artifacts", "post"),
        ("/agent/v1/tasks/{task_id}/artifacts/{purpose}", "put"),
    ]:
        content = paths[path][method]["requestBody"]["content"]
        assert set(content) == {"application/octet-stream"}
        assert content["application/octet-stream"]["schema"] == {
            "type": "string",
            "format": "binary",
        }
    for path in [
        "/v1/artifacts/{artifact_id}/content",
        "/agent/v1/artifacts/{artifact_id}/content",
    ]:
        assert set(paths[path]["get"]["responses"]["200"]["content"]) == {
            "application/octet-stream"
        }
    response = await agent_api.put(
        f"/agent/v1/tasks/{run_task['id']}/artifacts/stdout",
        headers={"Content-Type": "application/octet-stream"},
        content=b"binary\x00output",
    )
    assert response.status_code == 200
    response = await api.get(f"/v1/artifacts/{response.json()['id']}/content")
    assert response.headers["content-type"] == "application/octet-stream"
    assert response.content == b"binary\x00output"
    response = await agent_api.get(f"/agent/v1/artifacts/{artifact['id']}/content")
    assert response.headers["content-type"] == "application/octet-stream"
    assert response.content == b"initial state"


def test_forget_is_documented_separately_from_unbind():
    """Keep the account action, recovery signal and reinstall header in the protocol guide."""
    guide = (ROOT / "platform/api/docs/powercell.md").read_text()
    assert "POST /v1/connected-computers/{computer_id}/forget" in guide
    assert "computer_forgotten" in guide
    assert "X-PowerCell-Installation" in guide
