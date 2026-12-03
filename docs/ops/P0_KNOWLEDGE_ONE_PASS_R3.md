# P0_KNOWLEDGE_LIVE — R3 single-pass operator handoff
Supersedes R2 deployment instructions; source contract remains KNOWLEDGE_UI_ADAPTER_R2.md. This file is not authorization to activate production. C is sole production writer.
## Fixed repo-relative path map (no path guessing)
| Purpose | Exact path under verified Git root |
|---|---|
| Identity startup / bind actual adapter | services/api/identity/api.py |
| Staff and HQ knowledge HTTP transport | services/api/identity/knowledge_ui_api.py |
| Original catalog draft/release transport | services/api/identity/hq_catalog_api.py |
| Staff grant action | domains/workforce/identity/core.py |
| HQ page and assets | apps/hq-console/identity/catalog.html, catalog.js, catalog.css, knowledge-manager.js |
| Staff page | apps/staff-center/identity/knowledge.html |
| Staff JS and CSS (served /hq-assets/) | apps/hq-console/identity/knowledge-ui.js, knowledge-ui.css |
| Workbench link | apps/staff-center/identity/workbench.html, workbench.js |
| Existing ingress allowlist | platform/lighthouse/internal-stage/ingress.py |
| Read-only release inventory | platform/lighthouse/bsv1/catalog/preflight-knowledge.py |
| Real browser/API checks | tests/identity/test_knowledge_ui_browser.py, test_knowledge_ui_api.py, test_hq_catalog_ui_browser.py |
## 1. Resolve actual root exactly once
Use the existing C release record and actual service PID/systemd service to establish root. Do not invent /opt paths, search all / recursively, or deploy to a historical worktree. C confirms actual imported module path plus running SHA, not CWD alone. Keep original production release and backups. Fetch fixed reviewed PR67 commit, merge into actual C integration branch (preserve other projects); do not deploy entire PR branch over production. If C uses cherry-picking rather than merge ancestry, document equivalent reviewed scoped diff; do not force a false ancestry assertion.
## 2. Read-only release check
From exact merged Git root, after review and before release (replace placeholders with observed actual root and full reviewed SHA):
```sh
python3 platform/lighthouse/bsv1/catalog/preflight-knowledge.py --repo "$RELEASE_ROOT" --expect-sha "$MERGED_SHA" --candidate-sha "$REVIEWED_PR67_SHA"
```
This fails if scoped paths are absent, symlinked, dirty or not tracked at HEAD. It outputs a path/hash inventory, NOT production readiness. For private source, C obtains original Dec 3 package (no private data to public GitHub), extracts to approved private location, records original per-file hashes. Supply a local private JSON manifest mapping each exact basename (knowledge_core.py, pg_adapter.py, 001_knowledge.sql, knowledge.js, knowledge.css) to {"path":"absolute actual extracted path","sha256":"verified 64-hex digest"}. Do not guess their original directories. Run same command with --private-manifest "$PRIVATE_MANIFEST". A missing file is an explicit blocker, not permission to regenerate a new schema. If approved actual source is an equivalent newer version, reconcile manifest and source contract explicitly.
After release, C may add --runtime-unit "$ACTUAL_IDENTITY_SERVICE" to corroborate running PID CWD matches release root; this cannot independently attest loaded SHA. Never print service environment, credentials or source contents. Script is read-only, no migration or restart.
## 3. Bind real source (sole unresolved backend work)
Use original private core/adapter/migration, existing production catalog PostgreSQL, real store mapping and existing approval pipeline. One object app.state.bsv_knowledge_backend implements exact methods in adapter contract. Verify all methods, source revision tokens, permanent IDs, location ownership, idempotency and atomic revision checks. Existing C sale pipeline remains separate. No parallel database, fake fixture, replacement program or automatic grant. Only apply actual reviewed additive migration once if missing. Staff route checks current session and store.knowledge.read independent of POS. Real HQ grants use existing independent approval. Multiple store selection must be explicit, not first store by default.
## 4. One release / rollback boundary
After final CI and C integration acceptance, record actual fixed SHA, authorized entity/store scope, migration and restore plan, genuine backup and old release path. Do not re-run whole CI on production, only actual service startup/readiness, HTTPS routes and permission/write/readback tests. Use existing production release mechanism and C write lock, not new service or port. Preserve current menu HTML/CSS/JS/URL/QR bytes and historical orders. Release only approved real data; if failed, stop further writes and roll back code via prior release; do not blindly restore DB over legitimate orders. Reconcile irreversible transactions separately. No automatic retries of ambiguous approval writes; read authoritative queue.
## 5. Acceptance / stop
Staff on authorized real store logs in over public HTTPS, search actual approved product, standard and alternate states, exact store location, alternate revalidation on click, hidden/resumed/offline stale-data guard, unauthorized store rejection. HQ modifies actual recipe and location, sees error correction/undo, independently approves and publishes, staff sees same new version after fresh read; no other-store modification; guest menu unchanged for internal edits. Restart and read back. Check K structured bundle sales, formal retirement and asset registration against actual contracts; do not mark complete until delivered. If original source cannot be recovered, affected knowledge functions stay fail-closed. Report only exact missing dependency or failed check, no new architecture. No claim P0_KNOWLEDGE_LIVE without real host verification.
## R3 scope and engineering targets
48 CSS px touch targets, no hidden first-store selection, no stale alternate instructions after page return or network loss, fresh alternate evidence on click plus 60-second refresh while open (not a guarantee against every instant change; actual source expiry and on-bottle checks remain required). Undo is explicit snapshot restoration, not a promise to preserve edits made after the structure adjustment. Validate blank steps, duplicate item IDs, nonpositive/nonfinite amounts and missing units; real source owns actual allowed units and legacy text conventions. In-memory edits deliberately are not persisted to shared browser storage. No measured human efficiency claim without actual novice task trials. 
