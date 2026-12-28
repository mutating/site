# Agent transport recovery

The server advertises `powercell.recovery.v1`. Selected protocol rejections
expose a stable `code`:
`session_expired`, `task_expired`, `task_terminal`, `completion_conflict`,
`idempotency_conflict`, `capacity_conflict`, `agent_not_accepting`,
`task_not_awaiting_ack`, `task_not_startable`, `isolate_session_expired`,
`task_not_found`, and `assignment_obsolete`.
Do not interpret every HTTP 409 as an expired session or a successful delivery.

`POST /agent/v1/tasks/{task_id}/receipt` accepts the same TaskComplete JSON as
`complete` and the **original** `X-Agent-Session`. An ordinary worker uses the
current bearer for the same computer. Power Cell uses the bearer that originally
received the task. Either can reconcile the assignment from a new session. The
response is
`{ "accepted": bool, "active": bool, "task_status": string }`.

* `accepted` confirms that this exact normalized completion was committed earlier.
  Different content returns `completion_conflict` rather than confirming a result.
* `active` indicates that the original assignment can still accept a completion.
  It is false for expired/superseded sessions and terminal/expired tasks.
* `task_status` reports the original assignment state. A terminal cancel can be
  settled locally without treating its unaccepted result as confirmation of a
  linked run's delivery.
* Receipt lookup does not renew leases, dispatch work, change completion state or
  revive execution rights. With a valid bearer it returns `404` for a different
  computer or original session, or for a different Power Cell binding.

For a run the agent can include its command UUID in `X-Agent-Command`.
When the authenticated lookup finds no assignment in the requested scope,
the receipt endpoint returns HTTP 404 with a stable `code`. A nonexistent
task and a task belonging to another scope have identical responses for the
same caller, session and command.

* `task_not_found` rules out direct delivery for that assignment. Keep run
  output that could still supply a cancellation. Retry the receipt with
  backoff while that session remains open.
* `assignment_obsolete` additionally confirms that the supplied command has
  no open work or pending cancellation in the caller's current session. The
  agent can use the same cleanup rules as for an inactive `obsolete` run,
  after accounting for cancellations already received or in flight.
* A generic 404 has no such meaning. An agent getting one from an upload or
  completion must check the exact receipt before discarding saved results.

`ack` and `started` are already repeatable while their assignment is active.
`complete` deduplicates normalized content; artifact PUTs deduplicate size/SHA-256.
Session/capacity/eviction/cleanup operations retain their existing idempotency keys.
Agent retries use the existing bearer credential and the request's idempotency key.

The `throng.transport` logger emits JSON for HTTP attempts: UUID request ID,
method, **route template**, HTTP status, monotonic processing duration, global DB
write-lock wait and number of write transactions. Raw URL parameters/query strings,
request bodies and credentials are excluded. `X-Request-ID` accepts a
UUID or is replaced by a server-generated UUID, and is returned to the caller.
Empty queue polling uses reads and rechecks under the write lock before dispatching.
Lock wait includes failed and cancelled acquisitions; the write count includes
only successfully acquired transactions. An interrupted request therefore keeps
the timing needed to distinguish database contention from transport delay.

CI reservation requires both local creator authorization and a successful GitHub
repository check. Restoring local company permissions between the read snapshot
and final write lock cannot turn a skipped GitHub check into approval. A rejected
reservation records its authorization failure reason and allocates no isolate.

## Continuous verification

The server's ordinary API jobs verify receipts, exact replay, session expiry,
authorization, connection retries and transport logging using simulated clients
and local sockets. Fault-proxy lifecycle tests remain here as
server test-fixture checks. These jobs do not check out or build the native
application, and server releases do not depend on an application source revision.

The macOS application's CI checks client recovery, outbox behavior and the
URLSession transport. Its `network-api-contracts.yml` uses a local mock API
to verify dropped requests, lost committed replies, truncated responses,
interrupted uploads, delays and exact completion receipts.

Both repositories verify their side of the protocol independently with local
fixtures. Client mocks describe the wire contract and server tests exercise the
API implementation.
