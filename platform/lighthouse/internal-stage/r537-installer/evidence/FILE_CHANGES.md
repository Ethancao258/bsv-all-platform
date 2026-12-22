# Candidate file changes

- `services/api/bsv1/app.py`: narrow L1 operations allowlist, same internal/HTTP capability gate, existing store-scoped read authority for basic operations, sale create grant remains separate, pending payment protection includes visits transferred away from the seat, and store-scoped cleaning writes.
- `apps/store-console/bsv1/app.js`: GET timeout 8 seconds; state/full refresh single-flight; stale state rejected after logout; failed background sync backs off 2/4/8/15/30 seconds; existing POST request IDs and unknown-outcome review retained.
- `vendor/r3/onsite/tests/r537_operations.py`: isolated persistence, store-boundary, pending-payment, bathroom validation, concurrent replay and rollback checks.
- Installer scope writes only the two changed application files. It verifies all 99 registered server preimages and requires an independent exact base/target/changes/scope/Git SHA approval.
