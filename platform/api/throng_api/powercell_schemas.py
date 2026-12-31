"""Versioned additions to the existing execution transport."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, Field, model_validator

from throng_api.schemas import ComputerCreate, Input, ProtocolVersion
from throng_api.workload_images import POWERCELL_GUESTS

Budget = Annotated[int, Field(ge=0, le=2**60, strict=True)]
Isolation = Literal["vm", "shared"]
Reason = Literal[
    "capacity_reduced",
    "isolate_lost",
    "disabled",
    "battery",
    "thermal",
    "user_switched",
    "sleep",
    "disk_unavailable",
    "agent_quit",
    "logout",
    "lease_expired",
    "memory_pressure",
]


CredentialHash = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
GuestOS = Literal[*sorted({profile.os for profile in POWERCELL_GUESTS.values()})]
GuestArchitecture = Literal[
    *sorted({profile.architecture for profile in POWERCELL_GUESTS.values()})
]
GuestRuntime = Literal[*POWERCELL_GUESTS]


class ConnectionAttempt(Input):
    protocol_version: ProtocolVersion
    expected_revision: int = Field(ge=0, le=2**63 - 2, strict=True)
    credential_hash: CredentialHash | None = None


class ComputerConnection(ComputerCreate, ConnectionAttempt):
    credential_hash: CredentialHash
    assign_pool: bool = False
    os: GuestOS
    architecture: GuestArchitecture
    runtime: GuestRuntime
    isolation_modes: list[Isolation] = Field(min_length=1, max_length=2)

    @model_validator(mode="after")
    def matching_guest_profile(self):
        profile = POWERCELL_GUESTS[self.runtime]
        if (self.os, self.architecture) != (profile.os, profile.architecture):
            raise ValueError("Guest OS and architecture must match the runtime")
        return self


class ForgetComputer(Input):
    expected_revision: int = Field(ge=0, le=2**63 - 2, strict=True)


class ConnectionRevision(Input):
    revision: int
    connected: bool


class Capacity(Input):
    image_families: list[Literal["ghcr.io/actions/actions-runner"]] = Field(
        default_factory=list,
        max_length=1,
        description="Required for Power Cell. Send an empty list when no image families are available.",
    )
    revision: int = Field(ge=0, le=2**63 - 1, strict=True)
    accepting_work: bool
    mode: Literal["active", "idle", "suspended"]
    reason: str | None = Field(default=None, max_length=80)
    cpu_millis: int = Field(ge=0, le=1_000_000, strict=True)
    memory_bytes: Budget
    disk_bytes: Budget
    default_isolation: Isolation = "vm"
    network_enabled: bool = False
    internet_only: bool = True
    running_commands: int = Field(ge=0, le=1_000_000, strict=True)
    cpu_used_millis: Budget
    memory_used_bytes: Budget


class CapacityAccepted(Input):
    revision: int
    accepted: Literal[True] = True


class Cleanup(Input):
    cleanup_confirmed: Literal[True]


class OwnerCleanup(Cleanup):
    expected_revision: int | None = Field(default=None, ge=1, strict=True)
    protocol_version: ProtocolVersion | None = None


class Disconnect(Cleanup):
    reason: Reason


class Eviction(Disconnect):
    retry_allowed: bool = True


class NetworkAttempt(Input):
    created: AwareDatetime | None = None
    operation_id: UUID
    request_id: UUID
    method: str = Field(max_length=16)
    path: str = Field(max_length=2048)
    transport: Literal["direct"]
    session_id: UUID | None = None
    # Peer HTTP exchanges can retry a full window every 100 ms for 10 s.
    attempt: int = Field(ge=1, le=101)
    duration_ms: float = Field(ge=0, allow_inf_nan=False)
    status: int | None = Field(default=None, ge=100, le=599)
    error_domain: str | None = Field(default=None, max_length=128)
    error_code: int | None = None
    server_code: str | None = Field(default=None, max_length=128)


class DiagnosticRecord(Input):
    id: UUID
    created: AwareDatetime
    message: str = Field(max_length=1_000_000)
    session_id: UUID | None = None
    task_id: UUID | None = None
    uploaded: bool = False
    network: NetworkAttempt | None = None


class DiagnosticAccepted(Input):
    id: str
    sha256: str
