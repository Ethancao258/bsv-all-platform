# R5.3.7 cumulative candidate status — 2026-12-22

Status: CANDIDATE; not RELEASE_READY or FINAL. Offline transaction, backup, rollback, repeat-guard and recovery unit simulations pass, but the full requested SIGKILL journal-boundary and browser error/mobile/cross-device matrix is not complete. No production installation or database write was performed.

## Baseline and recovery

- Attached R5.3.6 archive SHA256: `883c465600966140aaf0c6df7529c8bc5bdc316058613f15c89fd9882e582151`.
- Authoritative 99-file baseline digest: `2ee0c12891a807a5ccd6d5d3b649741d6b7b59c6ce4a56b7130cfe9e7e45aa22`.
- 91/99 local exact preimages are present after restoring 14 matching Git blobs; 8 exact preimages remain unavailable. The installer verifies all 99 server entries and refuses drift. The 8 missing paths are unchanged by this candidate.

## Implementation

- `services/api/bsv1/app.py`: separate L1 operational routes from sale writes, use store-scoped POS read authority for operations, retain sale create authority, add pending-payment protection and store-scoped housekeeping updates.
- `apps/store-console/bsv1/app.js`: 8-second GET timeout, single-flight state/full refresh, stale response rejection after logout, and 2/4/8/15/30 second background retry backoff.
- `tests/r537/test_operations_capabilities.py`: four focused source policy tests.
- Installer adapted from the supplied R5.3.6 package for `BSV-R5.3.7-L1-OPERATIONS`. It verifies the registered base, locks, backs up SQLite and changed files, journals writes, checks health and recovery. It now requires a pre-existing independent code release grant and does not generate or mutate approval policy.

## Artifact and validation

- Artifact: `/workspace/BSV_ALL_R5_3_7_CANDIDATE.zip`
- SHA256: `314b9d0b0fbef0aada8fc06531a504d80bb9c74852a3e0e805b2adf49c8e73cf`.
- Package source commit: `b970a80dba754fd847e752ee2d143e8a02e7013e`.
- `python3 tests/r537/test_operations_capabilities.py`: 4 PASS.
- `python3 tests/r537/test_installer_recovery.py`: 8 PASS, including transaction/SQLite backup, health-failure rollback, pending recovery, drift/corrupt backup rejection, repeat-install verify/refusal.
- `python3 tests/r537/run_vendor_suite.py --baseline-src /workspace/r537_attach/src`: 12 suite groups PASS.
- `python3 tests/r537/test_browser_local.py --baseline-src /workspace/r537_attach/src`: Chromium PASS for login, persisted seat/bathroom operations, reconnect, zero JS errors (temporary SQLite, synthetic maps).
- Aggregate: 25 test items/groups PASS; 0 FAIL; live systemd/database/production browser acceptance NOT RUN. Archive self-verification: `INSTALLER_QUALITY_OK`, `ARCHIVE_VERIFIED 35`.

## Remaining blockers

1. Server read-only preflight is still pending. Live database/service acceptance and post-install business verification remain untested. Offline installer transaction, backup, recovery, and repeat-install logic are exercised against temporary files/SQLite with mocked systemd.
2. No independent `APPROVED_CODE_RELEASE` policy grant bound to the exact base, target, changes, scope and Git SHA has been confirmed. Installer refuses to proceed without it. The repository contains no command/API that provisions this grant; use the server owner’s established controlled policy workflow.
3. Eight original baseline preimages are unavailable locally. The observed current `services/api/identity/api.py` is preserved by exact SHA256 and never overwritten.
4. Knowledge material/image approvals were not changed because no approved real assets were supplied.

## Install command shape

After the artifact is uploaded to `/home/ubuntu/bsv-deploy/inbox/` and an independent exact-scope release grant exists, the candidate installer command is:

`cd /home/ubuntu/bsv-deploy/inbox && echo 'cf6db24132e704279c2ba6359c00c7d12a61f491e4c5b71673412b06a78c8e26  BSV_ALL_R5_3_7_CANDIDATE.zip' | sha256sum -c - && sudo python3 -I -B /home/ubuntu/bsv-deploy/inbox/BSV_ALL_R5_3_7_CANDIDATE.zip --install --approve-scope BSV-R5.3.7-L1-OPERATIONS`

Read-only preflight is `sudo python3 -I -B /home/ubuntu/bsv-deploy/inbox/BSV_ALL_R5_3_7_CANDIDATE.zip --preflight`. It verifies the actual archive SHA against the independent grant. The installer command requires the same exact independent grant. Neither has been run against production.
