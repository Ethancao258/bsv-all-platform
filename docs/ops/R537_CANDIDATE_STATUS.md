# R5.3.7 cumulative candidate status — 2026-12-22

Status: CANDIDATE; the G6 conditions for FINAL are not met. No production server or database operation was performed.

## Baseline and recovery

- Attached R5.3.6 archive SHA256: `883c465600966140aaf0c6df7529c8bc5bdc316058613f15c89fd9882e582151`.
- Authoritative 99-file baseline digest: `2ee0c12891a807a5ccd6d5d3b649741d6b7b59c6ce4a56b7130cfe9e7e45aa22`.
- 91/99 local exact preimages are present after restoring 14 matching Git blobs; 8 exact preimages remain unavailable. The installer verifies all 99 server entries and refuses drift. The 8 missing paths are unchanged by this candidate.

## Implementation

- `services/api/bsv1/app.py`: separate L1 operational routes from sale writes, use store-scoped POS read authority for operations, retain sale create authority, add pending-payment protection and store-scoped housekeeping updates.
- `apps/store-console/bsv1/app.js`: 8-second GET timeout, single-flight state/full refresh, and stale session response rejection after context invalidation.
- `tests/r537/test_operations_capabilities.py`: three focused source policy tests.
- Installer adapted from the supplied R5.3.6 package for `BSV-R5.3.7-L1-OPERATIONS`. It verifies the registered base, locks, backs up SQLite and changed files, journals writes, checks health and recovery. It now requires a pre-existing independent code release grant and does not generate or mutate approval policy.

## Artifact and validation

- Artifact: `/workspace/BSV_ALL_R5_3_7_CANDIDATE.zip`
- SHA256: `f171a2c31fd7412e21a6a9e2bfd70c5aa69ae6315429ef69d099a4e975444edb`
- Source commit pinned by package: `2efc89d25372158c98252da60e141b16951156d5`.
- `python3 tests/r537/test_operations_capabilities.py`: 3 PASS.
- `python3 -m py_compile services/api/bsv1/app.py`: PASS.
- `node --check apps/store-console/bsv1/app.js`: PASS.
- Package `python3 -I -B <zip> --verify`: `ARCHIVE_VERIFIED 54`; package quality reports `INSTALLER_QUALITY_OK`.
- These do not establish database, browser, device, or real installer business acceptance.

## Remaining blockers

1. No authorized target-server runtime/export was available. Live 99-file checks, database tests, service state, backup/restore, interrupted install, repeat install, and browser/device acceptance remain untested.
2. No independent `APPROVED_CODE_RELEASE` policy grant bound to the exact base, target, changes, scope and Git SHA is present. Installer refuses to proceed without it.
3. Eight source preimages remain unavailable locally. They are not changed files; server-side manifest verification is required.
4. Knowledge material/image approvals were not changed because no approved real assets were supplied.

## Install command shape

After the artifact is uploaded to `/home/ubuntu/bsv-deploy/inbox/` and an independent exact-scope release grant exists, the candidate installer command is:

`cd /home/ubuntu/bsv-deploy/inbox && echo 'f171a2c31fd7412e21a6a9e2bfd70c5aa69ae6315429ef69d099a4e975444edb  BSV_ALL_R5_3_7_CANDIDATE.zip' | sha256sum -c - && sudo python3 -I -B /home/ubuntu/bsv-deploy/inbox/BSV_ALL_R5_3_7_CANDIDATE.zip --install --approve-scope BSV-R5.3.7-L1-OPERATIONS`

This command has not been run. It is candidate-only and will stop if server preflight or the independently provisioned authorization does not match.
