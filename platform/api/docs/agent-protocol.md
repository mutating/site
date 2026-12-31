# Agent protocol v1

The API persists isolate assignments, resource reservations and command metadata.
The agent makes outbound HTTPS requests for lifecycle management. Each mutacomp
isolate can also accept one authenticated QUIC connection on a temporary UDP
socket. For the full wire contract, see `mac_agent/docs/direct-protocol.md`.
This document specifies the API side, including offline behavior. Power Cell uses its [UUID connection flow](powercell.md#connection)
for registration and credential provisioning. Its session flow starts at step 3.

## Enrollment and sessions

1. An owner registers the computer using `POST /v1/computers`. CPU, memory and
   disk describe capacity the owner permits the service to consume, not necessarily
   the whole machine. OS, architecture and runtime are exact-match capabilities.
   The request also requires `host_os` and `host_architecture` for the device
   running the agent. The server stores them with the inventory.
2. An owner calls `POST /v1/computers/{id}/credentials`. The returned random
   token is shown once. Store it in the agent's private configuration, never in
   an isolate. Rotating it revokes the old credential, invalidates its session and
   fails outstanding work while retaining reservations until cleanup.
3. Before establishing a NEW session, obtain the current generation from the
   journal or credential-authenticated `GET /agent/v1/session`. Stop and remove
   ALL agent-managed sandboxes and process trees from every previous generation,
   including after credential rotation, journal loss or a `null` server session.
   The observed generation is a concurrency guard, not a filter for cleanup.
   Persist a fresh
   handshake key and call `POST /agent/v1/session` with the credential,
   `Idempotency-Key: <persisted key>` and
   `{"protocol_version":1,"clean_start":true,"previous_session_id":"<observed session>"}`.
   Power Cell sends `protocol_version` explicitly as the integer `1`.
   Use `null` when no previous session exists. `clean_start` asserts completed
   cleanup. `previous_session_id` fences requests based on an obsolete generation.
   Retry an uncertain response with the SAME key and body. A current-session
   retry returns that session without cleanup or lease extension. A superseded
   key, expired session or mismatched previous generation returns
   `409 session_handshake_obsolete`. Read the current generation and complete
   cleanup before starting that session with a new key.
4. Persist the returned `session_id` and send it in `X-Agent-Session` for
   operations in the active session. [Receipt requests](network-recovery.md)
   use the session that received the task. A new session invalidates previous
   assignments and releases capacity only because the agent has asserted cleanup.
5. Renew the session with `POST /agent/v1/heartbeat`, well before the lease expires
   (for example every 15 seconds with the default 60-second lease). Claim requests
   do not renew it. Heartbeat runs independently of task execution and uploads.

Session responses identify the authenticated `computer_id`. Check it against
the saved binding before starting a session or renewing a lease. Heartbeat
also repeats the active `session_id`. Responses include `server_time` and
`lease_expires_at`. Calculate a
conservative local deadline from their difference and the local monotonic time
at request SEND, not receipt. Reserve a margin for delays. Handle machine sleep:
after wakeup, validate the lease before allowing work to continue. If renewal
fails until the local deadline, terminate sandbox process trees and cease work.
Never extend a lease just because the TCP connection remains open.

A transient connection failure within the lease permits reconnection with the
same session and durable agent journal. `409` for an obsolete/expired session
requires cleanup and a new session. `401` requires a valid credential. Neither
response authorizes repeating a user command in a new sandbox.

## Delivery, journal, acknowledgements

Call `POST /agent/v1/tasks/claim` with `{"wait_seconds":25,"limit":20}`. The
response includes session information and a `tasks` array. An empty response is
normal. Immediately issue the next poll; use bounded exponential backoff with
jitter after transport errors. Continue polling while commands execute so that
cancel/destroy tasks can be received promptly.

Each task includes `id`, `kind`, `computer_id`, `session_id`, `isolate_id`, optional
`command_id`, `payload` and `deadline`. Delivery is at least once. Unacknowledged
tasks can be returned repeatedly with the SAME task ID. Delivery does not mean
the command is running.

Persist the assignment in a local journal before acknowledging it through
`POST /agent/v1/tasks/{id}/ack`. Duplicates consult that journal rather than spawn
another process. Acknowledgement stops redelivery but does not complete the task
or extend its deadline. Acknowledged unfinished tasks remain inspectable through
`GET /agent/v1/tasks/{id}` after reconnection. Retain their IDs in the journal.

The journal also needs durable cancel tombstones by `command_id` and destruction
tombstones by `isolate_id`. Cancel/destroy can arrive before an earlier run/create
message is handled. Never start work covered by a tombstone, even if messages are
processed concurrently. Destruction stops all process trees and prevents delayed
creation of that isolate within the session. The server prioritizes destroy and
cancel tasks, but correctness must not depend on arrival order.

The journal cannot remove the ambiguity of a crash between recording a launch
and spawning the process. When execution cannot be reconciled safely, stop/clean
the previous session and report/recover the infrastructure failure. Do not
automatically launch an arbitrary command again.

## Task types

An isolate requested by mutacomp receives `create` and `destroy` assignments.
The [isolate channel](#isolate-channel) carries commands, cancellation,
snapshots and responses for these isolates. Server-managed jobs, including
GitHub Actions, use the server task and completion routes.

| Kind | Payload and obligation |
|---|---|
| `create` | `transfer` for mutacomp, or `state_artifact_id` and `limit` for a server job. Both carry `image`, OS/architecture/runtime, CPU/memory/disk limits. Create the sandbox, enforce limits, restore state, then acknowledge completion. |
| `run` | `command`, `shell`, `cwd`, `env`, `timeout_seconds`. Execute once inside the assigned sandbox, capture output and stop the entire process tree at its timeout. |
| `cancel` | `reason`, `run_task_id`; the envelope contains `command_id`. Persist cancellation, prevent any delayed launch, stop the process tree, then confirm completion. |
| `destroy` | Remove the isolate, its process trees and state. Confirm only when capacity can safely be reused. Already absent sandboxes count as successfully destroyed. |
| `snapshot` | Export the current sandbox state, upload the snapshot, then confirm completion. The server queues no competing commands during the snapshot. |

For Power Cell, publish limits and policy with `POST /agent/v1/capacity` in
each new session. Power Cell requires `image_families` on every report.
Send `[]` when no image families are available. A successful receipt contains
the submitted `revision` and `accepted: true`. The scheduler waits for a current report with
`accepting_work` set to true. It stores the effective network and isolation
policy on each new isolate. The bundled `ubuntu:24.04` image is available in
every eligible session. GitHub Actions images in the
`ghcr.io/actions/actions-runner` family also require `network_enabled` and
that family in the current report's `image_families`.

Commands use a string to match `throng`. With `shell=false`, use argument parsing
compatible with the plugin's documented command syntax and execute directly;
never silently enable shell interpolation. The first runtime should use the
same `suby` command semantics as the existing throng plugins. With `shell=true`,
execute through the explicitly supported sandbox shell. The agent defines and
advertises its runtime; unsupported commands/runtimes produce a failed operation.

`cwd` is relative to the isolate root. Validate it again after resolving symlinks.
For state archives, prohibit traversal, escaping links and archive expansion
beyond the disk quota. The HTTP service stores opaque bytes and does not validate
archive members. Never expose host mounts, daemon credentials or the container
engine socket to command processes. The runtime must enforce process, filesystem,
network and resource policies on the worker; the API is not a sandbox itself.

## Isolate channel

The authenticated client reads the per-transfer byte limit from
`GET /v1/artifacts/limit` and supplies a `transfer` descriptor with
`POST /v1/isolates`. During delivery of the `create` assignment, the API adds
the owner’s `limit` and a session-specific `ticket` to `transfer`. Treat the
ticket as a secret. Never log it or pass it through to the guest.

An isolate being destroyed still occupies an owner slot. If pending
cleanup alone would make room, a new direct reservation gets `429`
with `Retry-After: 1` and can be retried with the same idempotency key.
If active assignments alone fill the quota, the response remains `409`.

1. Collect local endpoints and query the API host on UDP 3478 from the same
   socket used for QUIC. The STUN service accepts a 20-byte IPv4 Binding request
   and returns XOR-MAPPED-ADDRESS. Publish the IPv4 candidates and ephemeral
   certificate with `POST /agent/v1/isolates/{id}/offer`. An empty candidate
   list allows HTTP fallback. The client reads that offer with its original
   token. The API includes the assigned `limit` alongside the ticket so the
   client and agent agree even if the policy changed after preflight.
   The client checks the certificate on the QUIC handshake. The agent validates
   the isolate ID and ticket in the first channel frame.
2. Poll `GET /agent/v1/isolates/{id}/transport` until it returns the client’s
   selection. Only use `http` when selected at setup. The authenticated
   `GET` and `POST` endpoints at `/agent/v1/isolates/{id}/relay?seq=N` carry
   one binary frame per request. The client uses the same path under `/v1`.
   Both transports allow 2,176 KiB of JSON after the `J` tag or 512 KiB of
   binary data after the `B` tag. The tag itself uses one additional byte.
   This allows 128 KiB for escaped whitespace and quoting before splitting
   commands into arguments. Guest RPC still uses a 2 MiB limit.
   Each peer keeps independent send and receive sequence numbers starting
   at zero. A repeated GET reads the same frame. Requesting the following
   sequence acknowledges the preceding frame. The agent’s `received` frees
   the final delivered state frame before provisioning. A `result` frees the
   delivered `run` with the same ID, leaving any queued `cancel` for the next GET.
   The client’s `ack` frees the final delivered result or snapshot frame. The sender
   can still retry that POST. On a 204 or 429, retry the same sequence.
   The API holds bounded transient queues in a single process.
   After 60 seconds without another byte of a POST body the API returns
   408, releases the upload slot and discards the partial frame without
   advancing its sequence. Progress restarts this timer.
   The agent keeps the same operation ID and increments the network attempt
   number on each HTTP retry, including 429 responses. Diagnostics accept
   attempt numbers 1–101 for the ten-second window with a 100 ms interval.
   The network transport for these API calls is `direct`.
3. Check the declared and received sizes against the assignment and verify the
   tar SHA-256 before restoration. Report disk capacity failures to the client.
   A successful `create` completion makes the isolate ready. Both transfer
   and provisioning have their own request budgets, defaulting to 600 s each.
4. Send results on the selected channel. Report metadata in batches of up to
   200 through `POST /agent/v1/isolates/{id}/events` independently of result
   delivery. The API accepts identical repeats and rejects conflicting data.
   Exclude command text, the environment, file contents and logs.
5. If an established channel fails, consider the isolate lost. Further attempts
   can run the same operation again on a fresh isolate. Ensure processes and
   temporary state are cleaned up at teardown or lease expiry.

## Server-managed command launch

After an actual command launch, send `POST /agent/v1/tasks/{id}/started`. Repeating
this notification does not reset its start time. It changes the command to
`running` unless cancellation is already pending. A fast completion may arrive
without a separate started event; the server accepts the final result.

## Server task completion and output

Send `POST /agent/v1/tasks/{id}/complete`. A normal command result is:

```json
{"outcome":"completed","returncode":1,"stdout":"1 failed","stderr":""}
```

Nonzero exit codes are completed commands with `success=false`. A command that
could not be launched uses `{"outcome":"failed","error":"..."}`. When a pending
cancellation has stopped the command, its run task can report
`{"outcome":"cancelled","returncode":-15,"stdout":"partial output"}`.
For an agent-enforced local timeout, send `outcome=timed_out` with the known exit
code and captured output. It is accepted without a prior server cancellation
request, so a slow controller tick cannot lose the result of a stopped process.
Only `run` tasks accept `cancelled` or `timed_out`; control tasks accept only
`completed` or `failed`.

Alternatively, complete the cancel task with `outcome=completed` once the stop is
confirmed. If the stop cannot be confirmed, fail the cancel operation.

Successful create/destroy tasks report `{"outcome":"completed"}`. Failed create
tasks still require cleanup; the server sends a separate destroy operation.
A failed or unconfirmed destroy quarantines the computer until a clean start.

Persist the exact completion and retry it until accepted. Duplicate identical
completions are idempotent. Changed completions, obsolete tasks and messages from
old sessions return `409`; they cannot overwrite a terminal result. If normal
completion wins a race against cancellation, cancellation may subsequently be
obsolete. This is expected. A successful HTTP response is sent after the result
and command status commit in the same transaction.

Inline stdout/stderr allow up to 1,048,576 characters each and must contain valid
Unicode without NUL. Invalid text receives `422`. Binary or larger output uses
`PUT /agent/v1/tasks/{id}/artifacts/stdout` or `/stderr` with a binary body BEFORE
completion. Repeating an identical upload for a task/purpose returns the same
artifact; different bytes produce `409`. Artifacts are automatically attached to
the completion result. For cancellation, upload partial logs through the task
whose completion is being reported.
Uploads must finish before the task deadline. The server checks it both before
accepting the body and after the transfer; an expired task receives `409`.

For snapshots, upload binary bytes using
`PUT /agent/v1/tasks/{id}/artifacts/snapshot`, then complete the task. The client
polls `/v1/operations/{id}` and obtains `artifact_id` for downloading the
state. The plugin is responsible for the state format; it can use tar archives.

Download initial state through `GET /agent/v1/artifacts/{id}/content`. This is
authorized only for states assigned to this computer's active session. The
`X-Content-SHA256` header lets the agent verify the transfer. All agent-uploaded
artifacts inherit the isolate owner; arbitrary owner IDs are never accepted.

## Power Cell extensions

Power Cell uses the same task and result transport, with UUID-based computer
connections, capacity policies and confirmed cleanup. The app connects the
`powercell-ubuntu-arm64-v1` runtime through
`PUT /v1/computers/{computer_id}/connection` and authenticates agent requests
with its agent credential. See [the Power Cell API contract](powercell.md).
