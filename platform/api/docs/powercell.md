# Power Cell connection protocol

The Mac creates a local UUID and uses it as the computer ID on each API.
The computer ID identifies the scheduler entry. The agent bearer authorizes
the agent, and `X-Agent-Session` identifies its active session.

The API advertises `powercell.connection.v2` in `GET /v1/agent-capabilities`.
The client checks the extension before sending login credentials.

## Connection

Sign in with `POST /v1/auth/login`. Send one authorized
`PUT /v1/computers/{computer_id}/connection` with the inventory fields,
`isolation_modes`, `assign_pool`, `company_id`, `expected_revision` and the
lowercase SHA-256 `credential_hash`. The client creates the `agt_` bearer
and stores it before sending the request. `assign_pool: true` and a null
`company_id` select a personal pool. The server commits ownership, resources
and the credential together and returns `{"computer_id":"…"}`.
An account signed in with a password can omit `assign_pool` and assign the pool
later through Connected Computers. Registrations made with a personal API token
are excluded from that list.

A new installation starts at revision zero. A fresh attempt for an existing
UUID reads `GET /v1/computers/{computer_id}/connection` with the account bearer.
A retry uses the original request, including its revision and hash. The server
stores a hash of the validated request with the agent credential. The original
account can confirm it after a lost reply, even after an inventory or pool edit.
Reusing the same credential hash with a different request returns
`409 connection_request_changed`. Starting over may replace an unused
key once the original account reads the new revision and verifies its access
to the pool. A binding that has started an agent session requires explicit
unbind. A connection attempt at the current revision returns
`409 computer_recovery_required` to the original account if it still manages
that computer. Its `X-PowerCell-Recovery-Fingerprint` header identifies the
existing key for confirmed account recovery. Unbind, key rotation, pool moves,
inventory edits and deletion advance the revision to fence off delayed requests. After
checking for an exact replay, a stale PUT returns `409 computer_connection_changed`.
A fresh attempt can reconnect the same UUID.

Cancel an uncertain attempt with an account-authorized
`DELETE /v1/computers/{computer_id}/connection` and its original
`credential_hash` and `expected_revision`. Before the PUT commits, the server
records the exact cancelled attempt. Other attempts at the same revision can
still connect. A delayed PUT for the cancelled attempt returns
`409 connection_attempt_cancelled` while the revision remains current.
A UUID without a computer record stays absent from Connected Computers.
If the PUT already created an unused binding, the originating account can detach
it while its revision is exactly one greater and both the hash and starting
revision match the PUT that created the binding. A later
inventory update, pool move or session keeps the binding intact. Cancelling a
pending attempt also works after losing access to the pool, and leaves the
current binding intact. A repeated or superseded cancellation confirms only
the requested attempt.

Account recovery via `POST /v1/computers/{computer_id}/unbind` requires
`cleanup_confirmed: true` and the connection being removed. An app with a
saved key sends its `expected_credential_hash`. The owner can also use the
fingerprint from the connection conflict, or the `expected_revision` read from
the connection endpoint. When both are supplied, both must match before unbinding.
A stale revision returns `409` if the targeted binding still exists. Cleanup for
a replaced key preserves the current connection. After pool removal, the original
account can finish unlinking its unassigned computer with the revoked key's fingerprint.

Agent requests use `Authorization: Bearer agt_…`. Requests tied to work also
carry the active `X-Agent-Session`; mutations retain the idempotency required
by the [agent protocol](agent-protocol.md).

Completion receipts and task diagnostics remain accessible to the credential
that received the assignment, including after opening a new session. A new
credential for the same computer starts its own task history.

Diagnostic records retain their original pool. The upload quota applies to
each computer and pool, and the original pool controls download access.
Moving a connected Mac between pools keeps its Benchset history. A new
connection for the same UUID starts with a fresh history and archives previous
measurements.

## Deployment

Apply `throng-api migrate` with the API stopped and a pre-migration database
backup. Revision `0030` retires previous Power Cell connections and preserves
computer and execution history. Connect those Macs again with the updated app.
CI routes that name a specific computer follow its Mac when the migration can
resolve its local UUID. Select the computer again in routes where that UUID was
unavailable.
Deploy the API before distributing the paired client.
Rolling back a database with archived Benchset results requires restoring a
backup from before `0030`.
