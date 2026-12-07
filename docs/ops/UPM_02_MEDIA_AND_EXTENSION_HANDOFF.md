# UPM-02 managed product photo / extension handoff

Incremental candidate; no production action or new database. Fixed prior P00–P08 SHA must remain unchanged while sole C is working.

## Real repository interfaces
- Existing canonical master: catalog.product.final_image_file and image_review_second, V9 C columns Z/AZ; employee reader already checks second approval and resolves via bsv_collab._media_file.
- Existing persistent path: BSV_PRODUCT_MEDIA_ROOT, default legacy reader /var/lib/bsv-all/media/products; release fallback is read only.
- Existing author/reviewer and durable request queue: hq_catalog_api; raw release package and locked executor bsv_hq_candidate/bsv_hq_release. No independent DB or publisher.
- Guest menu build currently projects photo=null; public images are relative assets/images paths. Do not point guest menu at private storage. Academy media uses its own restricted course lifecycle; don't reuse course records as product IDs.

## Implemented candidate
Only previously image-approved C replacement, through authorized HQ upload, bounded original bytes, trusted configured ClamAV scanner, static JPEG/PNG/WebP decode and reencode to metadata-free JPEG (Pillow), private content-addressed staging under existing draft root, exact digest preview in existing approval queue, separate author and reviewer, exact workbook field change via original converter, root-only immutable durable asset installation before original raw release activation. No user-controlled filesystem paths, no unapproved direct image field editing, no first approval state bypass. If raw activation fails, asset remains unreferenced; do not auto delete history.

## C integration procedure (same executor after current freeze)
1. Inspect actual PG/workbook dictionary C field mapping and second image status; validate known approved fixture without changing real data. Ensure package raw diff allows exact field and root worker has same environment. Never edit protected image review status.
2. Provision reviewed Pillow dependency in actual identity runtime (not in current lock; pin and record exact approved version/hashes in live dependency lock), verified clamdscan executable and working daemon; do not install on unrelated services. Set explicit BSV_PRODUCT_MEDIA_ROOT to actual durable directory and BSV_PRODUCT_MEDIA_CLAMDSCAN to trusted executable; both root-owned and not group/world writable through ancestors. Existing directory with incompatible ownership must be assessed, not recursively chmod/chown. Private root stays existing web-owned draft directory. Scanner must work with fdpass as that service user. Keep disabled if checks fail.
3. Set BSV_HQ_PRODUCT_PHOTO_ENABLE=1 in identity and locked publisher only after actual checks and approval; nginx request body cap must permit 3.8MB JSON, limit endpoint and verify CSRF and existing real grants. Test invalid MIME/content, oversize, scanner rejection, no permission, duplicate request, stale source, independent review, exact asset readback, restart/restore. Include persistent media and staged bytes in existing backup manifest; test recovery with canonical reference. No new timer.
4. Run relevant existing identity and bsv1 tests plus test_product_media.py, browser actual /hq/catalog and /recipes/ including actual image approval. Do not use synthetic results as host proof. Existing C photo approval status is required; new/previously unapproved images remain explicitly blocked pending formal first/second image approval contract.
5. Public publication deliberately not enabled by this candidate. Need actual guest origin asset directory/HTTPS base, cache behavior and actual approved sale projection; copy ONLY specifically approved product output to immutable public assets; verify file bytes and menu pointer over HTTPS; no private directory exposure. Use sole C and existing publisher lock. Preserve old photo on rollback, do not modify sales prices/availability/terms. The existing menu projection resetting photo to null must be addressed with verified approved asset association before enabling public media. Do not claim public dual sync yet.
6. Stop if real authority, scanner, reviewed dependency, dictionary, backup or true route unavailable; deliver independent unaffected functions. No production changes from this branch itself.

## Ten independent review disciplines / prioritized extensions
1. Asset engineering: immutable media, replacement approval; implemented candidate above.
2. Storage/recovery: existing backup jobs extend to durable product asset hashes and draft artifacts; actual backup coverage unknown, integration gate.
3. Menu/public projection: approved asset association + copy-only pointer release, no direct private exposure; next priority, real guest root unknown.
4. Product governance: first/second image approval must use actual policy; no self-approval or assumed statuses.
5. Knowledge: existing recipe revision and store location; extend images to materials/steps only using registered approved asset IDs, not invented tables.
6. Inventory/supply: join existing product/semifinished/material IDs to lot/expiry/stock, readiness must remain independently verified until real stock feed; no shadow inventory.
7. POS/sales: existing sale release snapshots; price and listing changes independent, do not auto treat K reference price as checkout.
8. Identity/organization: existing person TR, store grants and roster; optional main-store recommendation, explicit selection, no shared-account geolocation.
9. Observability: use existing release and audit receipts; expose status and stale dependencies, no personal or financial data to guest.
10. Delivery/reliability: one executor, additive patch, exact SHA, only focused tests, fail closed on unknown live contract.

No implementation claim for 2–10 beyond existing integration points and explicit acceptance scope. No speculative tables, second storage authority, new worker, or arbitrary service deployment. 

## Second increment — real public asset path (supersedes earlier statement that public publisher is unimplemented)
The same existing root-locked bsv_upm_menu_publish.py now supports an exact managed-photo candidate, with explicit upm_photo_enabled=true and public_photo_root bound to the actual site layout (menu data path /data/menu-public.json; asset root sibling assets/upm-products). Require existing approved listed C, exact raw receipt, canonical approved file hash, and explicit APPROVED_PUBLIC_PHOTO approval bound to candidate/previous/source digests. Copy only the immutable JPEG to the verified public root, verify exact HTTPS bytes and MIME before switching the menu pointer; do not modify price, sale identity, availability or package rules. Retry pending asset delivery without a second DB import; explicit APPROVED_PUBLIC_PHOTO_ROLLBACK restores previous menu pointer only, retains immutable bytes. Existing UPM .worker.lock is shared; no additional worker. Sale rebuild now retains existing valid public pointers, blocks missing or unsafe pointers rather than silently clearing. Review actual site root ownership, CDN path, authorized policy and real data before enabling. This is implemented candidate, not actual public deployment. UI now previews current approved image and selected local image; preserves unsent photo state and uses existing durable request receipts. Tests written; no live verification.

## Third increment — active-source media audit and asset-ID integrity
New HQ on-demand photo inventory reads the verified active workbook/PG source and actual existing resolver, then confirms source SHA did not change; reports missing, pending review, missing/invalid file, verified managed or accessible legacy, and unresolved asset-ID linkage. No writes, no periodic scanning, no new database. Managed image reads now enforce immutable digest and trusted persistent file; never fall back to packaged files for managed names. The real field dictionary confirms C Z (成品图文件名) is PUBLIC, C AQ (图片素材ID) is PUBLIC, C AY/AZ are RESTRICTED. Replacement preserves existing AQ and review flags; if AQ is nonempty the replacement is blocked until the actual authoritative asset ID semantics have been verified. Only set BSV_PRODUCT_MEDIA_EXISTING_ASSET_ID_MODE=STABLE_LOGICAL_VERIFIED in both runtimes when real references establish that AQ is a stable logical identity (not a specific image/version); otherwise retain block and use the existing asset authority. No invented ID and no undocumented override. All prior rows and bytes remain.

## Fourth increment — backup/restore byte manifest and one-pass commands
Added bsv_product_media_backup.py. It inventories actual persistent asset root, managed staged image bytes inside the original draft root, and optional actual public managed asset root. It refuses symlinks, nonregular files, overlapping roots and inconsistent managed hashes. It emits relative paths and SHA-256 only (private operator artifact); verification requires exact byte inventory in restored directories. It is NOT a backup archive and does not prove database restoration. Use existing backup service to archive these roots + existing whole draft directory + existing DB and approved menu JSON under the existing quiesce/lock; include manifest privately. No new timer. Restore to isolated paths first, compare manifest, then validate canonical image references and public pointer readback.

From actual integrated repo, use the existing service Python interpreter (no fake environment):
```sh
python -m unittest discover -s tests/bsv1 -p 'test_product_media.py' -v
python -m unittest discover -s tests/bsv1 -p 'test_upm_menu_publish.py' -v
python -m unittest discover -s tests/bsv1 -p 'test_upm_menu_copy.py' -v
bash tests/identity/check.sh
```
For asset manifest use already verified actual path variables (do not guess values):
```sh
umask 077
python services/api/bsv1/bsv_product_media_backup.py --media-root "$ACTUAL_MEDIA_ROOT" --draft-root "$ACTUAL_DRAFT_ROOT" --public-root "$ACTUAL_PUBLIC_PHOTO_ROOT" > "$PRIVATE_BACKUP_DIR/product-media-manifest.json"
python services/api/bsv1/bsv_product_media_backup.py --media-root "$RESTORED_MEDIA_ROOT" --draft-root "$RESTORED_DRAFT_ROOT" --public-root "$RESTORED_PUBLIC_PHOTO_ROOT" --verify "$PRIVATE_BACKUP_DIR/product-media-manifest.json"
```
If public path has not been approved, omit --public-root on both commands; label scope PRIVATE_ONLY. For existing private raw release use the existing worker, not a separate command. For a public photo after exact raw receipt, use existing root-controlled publisher:
```sh
python services/api/bsv1/bsv_upm_menu_publish.py --policy "$ACTUAL_ROOT_POLICY" --evidence "$ACTUAL_ROOT_EVIDENCE" --draft-id "$ACTUAL_APPROVED_DRAFT"
python services/api/bsv1/bsv_upm_menu_publish.py --policy "$ACTUAL_ROOT_POLICY" --evidence "$ACTUAL_ROOT_EVIDENCE" --draft-id "$ACTUAL_APPROVED_DRAFT" --approval "$ACTUAL_SIGNED_PHOTO_APPROVAL"
python services/api/bsv1/bsv_upm_menu_publish.py --policy "$ACTUAL_ROOT_POLICY" --evidence "$ACTUAL_ROOT_EVIDENCE" --draft-id "$ACTUAL_APPROVED_DRAFT" --inspect
```
Root policy must pass original exact SHA and sole worker checks and upm_copy_enabled, upm_shared_worker_lock_verified, upm_photo_enabled; only bind existing real paths. Public approval must be actual operator-authorized and match candidate SHA, previous SHA, active SHA, draft ID, legal scope and expiry. Never generate approval on behalf of an absent reviewer. No need for new deployment or data schema.
