# BSV ALL R5.3.7 CANDIDATE

Status: CANDIDATE, not FINAL. Scope: `BSV-R5.3.7-L1-OPERATIONS`.

The installer is derived from the supplied R5.3.6 guarded installer. It verifies all 99 registered preimages against `/etc/bsv-hq-catalog/code-manifest.json`, takes a consistent SQLite backup, uses the shared lock, journals source/manifest changes, checks runtime health, and includes transaction recovery. It refuses unknown drift and requires a pre-existing independent code release grant bound to this exact base, target, changes, scope, and Git commit. It does not create or overwrite approvals.

This is not deployable until the independent authorization exists and the server-side installer/browser/database acceptance matrix has passed. `python3 -IB BSV_ALL_R5_3_7_CANDIDATE.zip --verify` checks archive structure, checksums, Python/static quality only; it does not install or establish business acceptance.

Base digest: `2ee0c12891a807a5ccd6d5d3b649741d6b7b59c6ce4a56b7130cfe9e7e45aa22`
Target digest: `498140688274c7d47fe916d7969d4a600044863c7c50a4606b26c9e14daeeeb8`
Changes digest: `150cde885474e6ee27671b27dd4f8573ddad5eb946f2f41699077ba7529248df`
Source commit: `a3811cc1723f862656f8f4660dc3de195a518f37`
