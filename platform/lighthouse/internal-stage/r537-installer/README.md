# BSV ALL R5.3.7 CANDIDATE

Status: CANDIDATE, not FINAL. Scope: `BSV-R5.3.7-L1-OPERATIONS`.

The installer is derived from the supplied R5.3.6 guarded installer. It verifies all 99 registered preimages against `/etc/bsv-hq-catalog/code-manifest.json`, takes a consistent SQLite backup, uses the shared lock, journals source/manifest changes, checks runtime health, and includes transaction recovery. It refuses unknown drift and requires a pre-existing independent code release grant bound to this exact base, target, changes, scope, and Git commit. It does not create or overwrite approvals.

The package remains CANDIDATE. Some offline work-order cases (SIGKILL at every journal boundary and full browser error/mobile/cross-device matrix) are not run, so it is not RELEASE_READY. The read-only `--preflight` entry checks server conditions and the exact independently provisioned grant without changing live files or policy. `python3 -IB BSV_ALL_R5_3_7_CANDIDATE.zip --verify` checks archive structure, checksums, Python/static quality only; it does not install or establish business acceptance.

Base digest: `2ee0c12891a807a5ccd6d5d3b649741d6b7b59c6ce4a56b7130cfe9e7e45aa22`
Target digest: `d8f86124f18d51d555f6254ff726575d7e55798029be655efc62e4df187f97a2`
Changes digest: `bffd19ff88cd4ea2872ea8e5d634c468090fd0c991de388f8cd61d4d25dc194c`
Source commit: `8d4bdcc411503b4c7db95d0385737c66ec9707df`

Read-only server preflight: `sudo python3 -I -B /home/ubuntu/bsv-deploy/inbox/BSV_ALL_R5_3_7_CANDIDATE.zip --preflight` (run against the exact uploaded filename; the command validates package integrity and the same read-only server gates as install, including the exact release grant; L2-only PostgreSQL projection status is reported as deferred on this L1 scope).
