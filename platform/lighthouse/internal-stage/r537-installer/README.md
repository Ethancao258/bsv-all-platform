# BSV ALL R5.3.7 CANDIDATE

Status: CANDIDATE, not FINAL. Scope: `BSV-R5.3.7-L1-OPERATIONS`.

The installer is derived from the supplied R5.3.6 guarded installer. It verifies all 99 registered preimages against `/etc/bsv-hq-catalog/code-manifest.json`, takes a consistent SQLite backup, uses the shared lock, journals source/manifest changes, checks runtime health, and includes transaction recovery. It refuses unknown drift and requires a pre-existing independent code release grant bound to this exact base, target, changes, scope, and Git commit. It does not create or overwrite approvals.

This is not deployable until the independent authorization exists and the server-side installer/browser/database acceptance matrix has passed. `python3 -IB BSV_ALL_R5_3_7_CANDIDATE.zip --verify` checks archive structure, checksums, Python/static quality only; it does not install or establish business acceptance.

Base digest: `2ee0c12891a807a5ccd6d5d3b649741d6b7b59c6ce4a56b7130cfe9e7e45aa22`
Target digest: `cd88eb45d2e177b886e6302f5b06fa61fa350f672574797b59d0696d5e6625bb`
Changes digest: `bffd19ff88cd4ea2872ea8e5d634c468090fd0c991de388f8cd61d4d25dc194c`
Source commit: `65662e8337145bfe9851280c77ef88acb8560e8d`
