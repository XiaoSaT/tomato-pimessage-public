# Tomato PiMessage protocol v1

Deployment URL: your own HTTPS origin, for example `https://notify.example.com/pi-notify/`. All production connections require verified TLS. No secrets in query strings.

## Event
The canonical TypeScript contract is `packages/protocol/src/index.ts`. Synthetic fixture events are in `tests/fixtures/events.json`.

- `eventId`: stable opaque hexadecimal/UUID id, unique across publishers. Duplicate identical payload returns the original sequence. A different payload under the same id is a conflict.
- `kind`: ready (one interaction settled, not a claim of task success), failed (final model error), cancelled (optional), waiting, waiting_resolved (silent control event, `relatesTo` names the waiting id).
- `projectId` and `sessionId`: SHA-256 hashes, never local absolute paths.
- `summary`: visible assistant text only, off by default (zero characters), at most 500 Unicode code points. Payload max 8 KiB.
- server adds monotonically increasing `seq` and `receivedAt` after transactional persistence.

## Routes
- `GET healthz`: minimal unauthenticated liveness.
- `POST v1/events`: publisher bearer; persist before acknowledging.
- `GET v1/events?after=0&limit=100`: subscriber bearer; ascending events, latestSeq/oldestSeq, hasMore and truncated.
- `GET v1/stream?after=0`: WSS with Authorization header; ordered event frames `{type:"event",event:{...}}`, ending catchup with `{type:"caught_up",latestSeq,oldestSeq,truncated}`. Frames above the snapshot are buffered until catchup drains. Clients advance cursor only in the same transaction as inserting events. Reconnect from the persisted cursor.
- `POST v1/pair`: single-use expiring high-entropy code; returns one subscriber token, never reusable code.
- `POST v1/acks`: subscriber bearer; `{seq,state:"received"|"read"}`; only the authenticated subscriber's own receipts. A publisher cannot read receipts or history.

HTTP 200/201 means the server persisted the event, not that a subscriber saw it. The API supports per-subscriber receipts for external clients; the bundled browser and Windows inboxes track reads locally and do not send receipts.

## Security and limits
No remote execution/reply/approval API. No open registration or public admin. Bearer tokens are random 256-bit values and stored server-side only as SHA-256 hashes. Pairing codes expire after ten minutes. Schema and role validation happen before websocket upgrades. Revoked subscribers lose live connections. Rate limits apply to pairing, publishing and acknowledgements.

Retain at most 1000 events / seven days. An expired cursor reports truncation instead of silently claiming complete history. The standalone SQLite volume must not be mounted into the public proxy. Logs must exclude bodies, tokens and summaries. This is transport encryption, not end-to-end encryption.
