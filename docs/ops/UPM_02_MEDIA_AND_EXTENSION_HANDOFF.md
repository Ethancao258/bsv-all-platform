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
