# R5.3.7 candidate test results

Date: 2026-12-22. Package status: CANDIDATE, not FINAL. Package functional commit: `b970a80dba754fd847e752ee2d143e8a02e7013e`.

## Passed

- `python3 tests/r537/test_operations_capabilities.py` — 4 PASS (R5-L1 explicit allowlist, sales gate separation, internal dispatch gate ordering).
- `python3 tests/r537/run_vendor_suite.py --baseline-src /path/to/extracted/R537_baseline_handoff/src` — 12 PASS across foundation/search/extended/canonical/HTTP/maps/payment/auth/media and R5.3.7 housekeeping checks in L1/L2. Uses synthetic maps only in temporary test copies with matching temporary digest substitutions; no fixture enters product payload.
- `python3 -m py_compile services/api/bsv1/app.py` — PASS.
- `node --check apps/store-console/bsv1/app.js` — PASS.
- `python3 -B quality.py` in extracted package — `INSTALLER_QUALITY_OK`.
- `python3 tests/r537/test_browser_local.py --baseline-src /workspace/r537_attach/src` — Chromium PASS: employee login, seat cleaning persisted as CLEAN, four-item bathroom check persisted once, reconnect recovered, zero JS page errors; temporary SQLite and synthetic maps only.
- `python3 tests/r537/test_installer_recovery.py` — 8 PASS: transaction+SQLite backup, health-failure rollback, pending-marker recovery, unknown drift refusal, corrupt backup refusal, repeat-install verification and drift refusal. Temporary files/SQLite; systemd mocked.
- `python3 -I -B <package.zip> --verify` — `INSTALLER_QUALITY_OK`, `ARCHIVE_VERIFIED 35`. Release grant now also binds the executing ZIP SHA256 via a value computed by the archive entrypoint.
- Baseline map SHA256 of sorted compact manifest — `2ee0c12891a807a5ccd6d5d3b649741d6b7b59c6ce4a56b7130cfe9e7e45aa22`.
- R5.3.6 input ZIP SHA256 — `883c465600966140aaf0c6df7529c8bc5bdc316058613f15c89fd9882e582151`.

These checks do not prove business behavior or successful installation.

## Blocked / not run

- Operator provided a read-only manifest and source-hash export. Current source hash for `services/api/identity/api.py` is registered as an exact preserved variant. Full server preflight and installer run remain NOT RUN.
- Local Chromium acceptance ran; real-device and full mobile/error-classification matrix remain NOT RUN.
- Cleaning/bathroom transaction persistence and timer duplicate behavior across devices were not tested against the actual database.
- Installer transaction, SQLite backup, rollback, pending recovery and repeat guards were exercised offline with temporary files/SQLite and mocked systemd. SIGKILL at every journal boundary and target-runtime service restoration remain NOT RUN.
- Independent `APPROVED_CODE_RELEASE` policy binding is not present in the handoff and must be provided through the authorized release process. This installer never creates it.
- 8 original exact preimages remain unavailable locally; the one observed current server variant is recorded and preserved. Installer checks all 99 files before changes.

No production data, policy, service, payment state, or source directory was changed.

- Server operator read-only preflight evidence: 99-file manifest recomputes to the registered base digest; one observed file differs. The candidate binds the exact observed API file hash as preserved, unmodified state.

- `python3 tests/r537/test_installer_recovery.py` — 8 PASS: transaction success + consistent SQLite backup; simulated post-start health failure rollback; pending-journal recovery; refuse unknown rollback drift; refuse corrupt backup; repeat-install clean verification; repeat-install drift refusal. Temporary filesystem/SQLite only; systemd is mocked.
- Current aggregate: 4 focused permission tests, 8 installer transaction/recovery tests, 12 vendor suite groups, 1 local Chromium end-to-end test; all passed (25 checks/groups).
- Installer --preflight command added to archive. Live server preflight and actual systemd/database install/post-install checks remain NOT RUN.

- Preflight extraction root fixed after server-observed trust failure: root-only preflight/install extraction now uses `/root` (private temp dir), not world-writable `/tmp`. Package self-verification re-run passed.

- Preflight scope test: L1 defers the PostgreSQL projection-reader permission result exactly as the installer deploy path does; L2 still requires a matching reader. Output marks the deferred condition in orange.
