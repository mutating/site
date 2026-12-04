"""Owner cleanup detaches execution attachments without touching other owners."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest

from throng_api.artifacts import delete_owned_artifacts
from throng_api.file_storage import SqliteFileStorage
from throng_api.models import (
    AgentTask,
    Artifact,
    CIRoute,
    Command,
    CommandResult,
    Computer,
    FileRecord,
    Isolate,
    TaskArtifact,
    User,
)

pytestmark = pytest.mark.anyio


async def test_owner_cleanup_detaches_only_owned_execution_references(memory_database):
    """Cleanup removes owned artifacts and clears only their execution links.

    Why: leaving own links would trip foreign keys during account deletion, while
    deleting or nulling another owner's attachments would corrupt its history.
    """
    now = datetime.now(UTC)
    async with memory_database.write() as session:
        owner = User(
            email="owner@example.com",
            password_hash="hash",
            first_name="Owner",
            last_name="Example",
        )
        other = User(
            email="other@example.com",
            password_hash="hash",
            first_name="Other",
            last_name="Example",
        )
        session.add_all([owner, other])
        await session.flush()

        storage = SqliteFileStorage(session)
        owner_file = await storage.create("owner.bin", b"owner")
        other_file = await storage.create("other.bin", b"other")
        owner_artifact = Artifact(user_id=owner.id, file_id=owner_file.id)
        other_artifact = Artifact(user_id=other.id, file_id=other_file.id)
        session.add_all([owner_artifact, other_artifact])
        await session.flush()

        computer = Computer(
            registered_by_user_id=other.id,
            os="linux",
            architecture="amd64",
            runtime="oci",
            disk_bytes=4096,
        )
        isolate = Isolate(
            user_id=other.id,
            state_artifact_id=other_artifact.id,
            status="destroyed",
            image="python:3.12",
            os="linux",
            architecture="amd64",
            runtime="oci",
            cpu_millis=1000,
            memory_bytes=1024,
            disk_bytes=4096,
            expires_at=now,
            provisioning_deadline=now,
            destroyed_at=now,
        )
        session.add_all([computer, isolate])
        await session.flush()

        route = CIRoute(
            user_id=other.id,
            created_by=other.id,
            installation_id=1,
            repository_id=2,
            repository_owner_id=3,
            repository="owner/repository",
            workflow_path=".github/workflows/ci.yml",
            ref="refs/heads/main",
            job_key="test",
            computer_ids=[],
            cpu_millis=1000,
            memory_bytes=1024,
            disk_bytes=4096,
            preparation_seconds=60,
            timeout_seconds=600,
            max_parallel=1,
            state_artifact_id=other_artifact.id,
        )
        command = Command(
            isolate_id=isolate.id,
            sequence=1,
            command="pytest",
            timeout_seconds=1,
            queued_deadline=now,
        )
        session.add_all([route, command])
        await session.flush()

        result = CommandResult(
            command_id=command.id,
            success=True,
            stdout_artifact_id=owner_artifact.id,
            stderr_artifact_id=other_artifact.id,
        )
        owned_task = AgentTask(
            computer_id=computer.id,
            session_id=str(uuid4()),
            isolate_id=isolate.id,
            command_id=command.id,
            kind="run",
            deadline=now,
            artifact_id=owner_artifact.id,
        )
        other_task = AgentTask(
            computer_id=computer.id,
            session_id=str(uuid4()),
            isolate_id=isolate.id,
            kind="run",
            deadline=now,
            artifact_id=other_artifact.id,
        )
        session.add_all([result, owned_task, other_task])
        await session.flush()
        session.add_all(
            [
                TaskArtifact(
                    task_id=owned_task.id, purpose="stdout", artifact_id=owner_artifact.id
                ),
                TaskArtifact(
                    task_id=other_task.id, purpose="stdout", artifact_id=other_artifact.id
                ),
            ]
        )
        await session.flush()

        owner_id = owner.id
        owner_artifact_id = owner_artifact.id
        owner_file_id = owner_file.id
        other_artifact_id = other_artifact.id
        other_file_id = other_file.id
        result_id = result.command_id
        owned_task_id = owned_task.id
        other_task_id = other_task.id

        await delete_owned_artifacts(session, user_id=owner_id)
        session.expire_all()

        assert await session.get(User, owner_id) is not None
        assert await session.get(Artifact, owner_artifact_id) is None
        assert await session.get(FileRecord, owner_file_id) is None
        assert await session.get(Artifact, other_artifact_id) is not None
        assert await session.get(FileRecord, other_file_id) is not None

        result = await session.get(CommandResult, result_id)
        assert result is not None
        assert result.stdout_artifact_id is None
        assert result.stderr_artifact_id == other_artifact_id
        owned_task = await session.get(AgentTask, owned_task_id)
        assert owned_task is not None and owned_task.artifact_id is None
        other_task = await session.get(AgentTask, other_task_id)
        assert other_task is not None and other_task.artifact_id == other_artifact_id
        assert await session.get(TaskArtifact, (owned_task_id, "stdout")) is None
        assert await session.get(TaskArtifact, (other_task_id, "stdout")) is not None
