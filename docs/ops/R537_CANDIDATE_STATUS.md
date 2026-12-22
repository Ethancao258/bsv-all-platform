# R5.3.7 candidate status — 2026-12-22

Status: CANDIDATE; not safe for server installation and not FINAL.

Input: attached `R537_baseline_handoff.zip`; baseline registered digest `2ee0c12891a807a5ccd6d5d3b649741d6b7b59c6ce4a56b7130cfe9e7e45aa22`. Exact code preimages recovered: 77/99. Missing: 22 (listed in `R537_ASSET_AUDIT.md`).

Candidate artifact: `/workspace/BSV_ALL_R5_3_7_CANDIDATE.zip`, SHA-256 `b0a1cbe4437947f79a53f7074058d0dda2c5e8684e6973cfb92be81b6199e441`. It contains two verified-baseline source files plus manifest and blocker/change notes. It intentionally contains no runnable installer.

Changes in artifact: narrow R5-L1 operations allowlist in BSV1 backend and 8 second timeout on UI JSON GET. These changes do not satisfy the complete work order. In particular device authorization still passes `pos.order.create` for operations, so a fully authorized independent operations grant cannot be established from the recovered code. Bathroom idempotency, reconnect state machine, knowledge assets, and full installer work are incomplete.

Validation run: `python3 -m py_compile /workspace/r537_candidate/payload/services/api/bsv1/app.py` PASS; `node --check /workspace/r537_candidate/payload/apps/store-console/bsv1/app.js` PASS. These are syntax checks only. Business and browser acceptance were not run. No DB migration. No production access, deployment, approval, service stop, or data write occurred.

Blockers: recover exact 22 missing source preimages from an authorized read-only server export or matching Git blobs; verify actual installer policy and service/DB recovery requirements; implement and run the R537 test matrix including browser acceptance; then generate a real approval-bound installer and FINAL package only after critical gates pass. Do not install this candidate.
