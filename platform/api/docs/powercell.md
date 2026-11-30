# Power Cell connection protocol

The Mac creates a local UUIDv4 and uses it as the computer ID on each API.
The computer ID identifies the scheduler entry. The agent bearer authorizes
the agent, and `X-Agent-Session` identifies the session used by an operation.

The API advertises `powercell.connection.v3` in `GET /v1/agent-capabilities`.
The app checks it before sending login credentials.

## Connection

Sign in with `POST /v1/auth/login`. Send an account-authorized
`PUT /v1/computers/{computer_id}/connection` with `protocol_version: 3`,
`expected_revision`, the inventory and the lowercase SHA-256 `credential_hash`.
The Mac saves its random `agt_` bearer and the request before sending the PUT.
Revision zero is the first connection. Use a read of `GET .../connection` to
obtain the revision and connected status during reconnection or recovery.
A computer counts as connected if it has an agent key or a password
registration awaiting a pool. A management entry can still be available
for connection.

The API commits the inventory, pool and key together and returns
`{"computer_id":"…"}`. An exact retry by the same account with the same key and
original revision returns that acknowledgment. Inventory edits and pool moves
use their management endpoints. A different key cannot replace an existing
connection in a PUT. The owner can recover it using the current revision from
the conflict response or the connection endpoint.

`assign_pool: true` with a null `company_id` selects a personal pool. Password
logins can defer pool selection through Connected Computers. A personal API
token registration is excluded from that list. If access to a requested
organization has changed, choose an available pool.

## Cancellation and recovery

Cancel an uncertain PUT using an account-authorized
`DELETE /v1/computers/{computer_id}/connection` with `protocol_version: 3`,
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
`/v1/computers/{computer_id}/unbind` with `protocol_version: 3`,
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

Deleting a computer removes it from the inventory and keeps its UUID, revision
and execution history. Diagnostic records retain their original pool. The upload
quota applies to each computer and pool. The original pool can still download
unexpired reports from computers retired by the migration.
Moving a connected Mac between pools keeps its Benchset history. A new
connection for the same UUID starts with a fresh history and archives previous
measurements.

## Deployment

Apply `throng-api migrate` through revision `0032` with the API stopped and a
pre-migration database backup. Migration `0030` retires the old registrations,
while `0031` retains their history and releases references to former registrants.
Reconnect those Macs with the updated app and select their previous pool. CI
selections follow their Macs where the migration could resolve a UUIDv4.
Reselect the others in CI.

Migration `0032` preserves registered UUIDs and their connection revisions.
The v3 client and connection endpoints require UUIDv4. For a custom installation
that used a different UUID version, detach the prior connection with its saved
agent key and connect using a UUIDv4. Deploy the API and client together for
`powercell.connection.v3`. Start unfinished
v2 connections again. If the server already registered that UUID, the app offers
confirmed unbinding before reconnecting. Restore a pre-migration backup if an
operational rollback requires old attempt receipts.
