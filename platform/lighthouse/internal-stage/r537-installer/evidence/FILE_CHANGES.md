# Candidate file changes

- `services/api/bsv1/app.py`: adds a narrow four-route R5-L1 operations allowlist; unknown writes and sales writes stay denied; device operations use the existing store-scoped `pos.order.read` authority while sale writes retain `pos.order.create`; internal dispatch checks the same capability; seat cleaning rejects open visits and pending/unknown payment state and writes store-scoped rows; bathroom updates are store-scoped; existing command replay deduplication is retained.
- `apps/store-console/bsv1/app.js`: JSON GET timeout is 8 seconds; overlapping full refreshes and state fetches share one in-flight promise; login/session invalidation prevents an older response from replacing the new context.
- `tests/r537/test_operations_capabilities.py`: three focused tests against source capability policy and internal dispatch ordering.
- Installer scope is limited to the two code files above. Its release grant must be provisioned independently and match the exact base/target/changes/scope/Git SHA. Package preflight verifies all 99 registered baseline entries.
