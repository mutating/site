# Power Cell connection protocol

The agent creates a local UUIDv4 and uses it as the computer ID on each API.
The computer ID identifies the scheduler entry. The agent bearer authorizes
the agent, and `X-Agent-Session` identifies the session used by an operation.

`GET /v1/agent-capabilities` advertises `powercell.connection.v1` for existing
bindings and `powercell.connection.v2` for registration with host inventory.
The app checks for a connection marker before signing in and requires
`powercell.connection.v2` before registration.
The account request uses `protocol_version: 1` for the agent protocol.
Registration requests missing both host fields receive
`400 computer_host_inventory_required` so an older agent can keep its saved attempt.

## Connection

Sign in with `POST /v1/auth/login`. Send an account-authorized
`PUT /v1/computers/{computer_id}/connection` with `protocol_version: 1`,
`expected_revision`, the inventory and the lowercase SHA-256 `credential_hash`.
The agent saves its random `agt_` bearer and the request before sending the PUT.
Revision zero is the first connection. Use a read of `GET .../connection` to
obtain the revision and connected status during reconnection or recovery.
A computer counts as connected if it has an agent key or a password
registration awaiting a pool. A management entry can still be available
for connection.

The inventory requires `host_os` and `host_architecture` for the device running
the agent, and `os`, `architecture` and `runtime` for the task environment.
For example, a Mac sends `macos` and `arm64` for the host and `linux`, `arm64`
and `powercell-ubuntu-arm64-v1` for the bundled guest. The server keeps the host
fields in the database. The server can fill both fields when a retry acknowledges
a connection that was committed before the host inventory migration.

The API commits the inventory, pool and key together and returns
`{"computer_id":"…"}`. A retry with the same account, key and original revision
returns that acknowledgment and preserves the recorded inventory and pool.
Inventory edits and pool moves use their management endpoints. Replacing an
existing key requires owner recovery at the current revision from the conflict
response or the connection endpoint.

`assign_pool: true` with a null `company_id` selects a personal pool. Password
logins can defer pool selection through Connected Computers. A personal API
token registration is excluded from that list. If access to a requested
organization has changed, choose an available pool.

## Cancellation and recovery

Cancel an uncertain PUT using an account-authorized
`DELETE /v1/computers/{computer_id}/connection` with `protocol_version: 1`,
the original `expected_revision` and `credential_hash`. If the UUID is still
free at that revision, cancellation advances it. Any PUT still using the old
revision is then stale, and a previously unknown UUID stays out of Connected
Computers. If the PUT won, cancellation may revoke only the originating
account's matching key before a session or an accepted measurement or diagnostic
report. The current pool administrator can learn that
the matching connection survived and proceed to explicit recovery.
If the targeted connection survives, the
response is `{"unbound":false,"computer_id":"…","revision":…}`. Explicit owner
recovery can then target that revision. A settled cancellation responds with
`{"unbound":true,"computer_id":"…"}`. More recent bindings cannot be detached
by a delayed cancel.

PUT and DELETE reject a revision ahead of the server with
`409 computer_connection_revision_ahead`. The client keeps its saved attempt
available for retry while the server is behind.

To recover an existing connection, the owner confirms local cleanup and POSTs
`/v1/computers/{computer_id}/unbind` with `protocol_version: 1`,
`cleanup_confirmed: true`, the connection's `expected_revision` and an
`Idempotency-Key`. The API checks the current owner and target revision before
revoking the key or settling work. Unbind and deletion advance the revision.
An earlier revision is acknowledged as already retired. The acknowledgement
can be replayed by the same account and leaves any newer connection active.
A password registration keeps its revision while it is unpooled and awaiting
explicit unbind. Removing a pool from an API-token registration retires its
revision immediately.
If the pending key cannot be read, the client can fence a free revision by
omitting the hash from cancellation. Use owner-confirmed cleanup for a
connection that already exists.

Agent requests use `Authorization: Bearer agt_…`. Operations in the active
session carry its ID in `X-Agent-Session`. Mutations retain the idempotency
required by the [agent protocol](agent-protocol.md).

[Completion receipts](network-recovery.md) carry the assignment's original
session ID. Receipts and task diagnostics remain accessible to the credential
that received the assignment, including after opening a new session. A new
credential for the same computer starts its own task history.

`DELETE /v1/computers/{computer_id}` removes the current inventory entry at that
UUID. Owner unbind targets a specific connection revision. Inventory deletion
keeps the UUID, revision and execution history. Diagnostic records retain their
original pool. The upload quota applies to each computer and pool.
Moving a connected Mac between pools keeps its Benchset history. A new
connection for the same UUID starts with a fresh history and archives previous
measurements.

## Forgetting an installation

Only the connected account can call
`POST /v1/connected-computers/{computer_id}/forget`. Send an `Idempotency-Key`
and a JSON body with `expected_revision` equal to the roster item's
`connection_revision`. For the connected account, `GET /v1/computers/{computer_id}`
returns the revision with the displayed details. When both snapshots are
available, use the earlier revision so that a concurrent reconnection
requires a fresh confirmation. Keep both values unchanged when retrying an uncertain
response. Success returns 204. A newer binding returns 409. Managing a pool
alone grants no permission to forget another user's installation.

Forgetting removes the computer from live inventories, settles active work,
archives measurements and permanently retires the UUID. Historical rows remain.
Requests authenticated with the retired agent key return 401 with the code
`computer_forgotten`, including session discovery and unbind retries. Account
connection and recovery requests for that UUID return 409 with the same code.
A client with a published or recovered UUID sends it in
`X-PowerCell-Installation` on `POST /v1/auth/login`. After validating the
password, the API rejects a forgotten UUID with the same 409 before issuing
a session. This also covers a reinstall with a restored benchmark archive.
The agent sends the same installation header alongside its agent key.
The UUID must match the authenticated computer. Retirement covers every OS
profile with this UUID, including profiles with earlier keys and unpooled
devices with no surviving key hash. The header alone grants no access.
Only this explicit signal triggers replacement. An ordinary 401 never does.

After a reinstall without local data, Android may derive a successor that
was also forgotten. The app checks each derived UUID with
`GET /v1/agent-capabilities` and `X-PowerCell-Installation`, without credentials.
Only a 409 with `computer_forgotten` advances to another UUID. An active UUID
and an unknown UUID receive the same normal capabilities response.

The app stops work, discards the binding, reports and onboarding state,
publishes a fresh UUIDv4 and shows sign-in. It must register with a new key,
measure performance again and avoid restoring prior measurements from backup.
A paused client can use `GET /agent/v1/session` without opening a lease.

## Deployment

Apply `throng-api migrate` through revision `0040` with the API stopped and
a database backup. Check that the API advertises `powercell.connection.v2`.
Connect a Mac, run a task from its chosen pool, then unbind and reconnect it
using the same installation UUID.
