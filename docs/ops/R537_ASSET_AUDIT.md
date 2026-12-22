# R537 asset audit — 2026-12-22
Actual R536 archive retrieved, 280141 bytes, expected SHA256 883c465600966140aaf0c6df7529c8bc5bdc316058613f15c89fd9882e582151. Reconstructed full 99-file hash map by merging release/config/code-manifest.json files from BSV_R5_LIVE_DELTA.zip (81 entries) with manifest.json changed_files from R536 (25 entries). Canonical SHA256 of sorted compact JSON equals operator-verified live digest 2ee0c12891a807a5ccd6d5d3b649741d6b7b59c6ce4a56b7130cfe9e7e45aa22. 77 exact source preimages recovered from payload and live/src; 22 missing exact bytes:
- apps/hq-console/identity/catalog.js
- services/api/identity/hr_doc_challenge.py
- config/modules/identity-v2-r2.json
- services/api/bsv1/bsv_device_pos.py
- services/api/bsv1/manage_staff.py
- services/api/identity/hr_doc_switch.py
- config/modules/bsv1-handoff.json
- apps/hq-console/identity/knowledge-manager.js
- services/api/identity/seed_isolated.py
- services/api/bsv1/bsv_growth_pos.py
- services/api/identity/hr_doc_ess.py
- services/api/identity/config.py
- services/api/bsv1/bsv_cx_f_service.py
- config/modules/customer-growth-v1.json
- config/modules/identity-data-sources.json
- apps/hq-console/identity/catalog.html
- config/modules/customer-growth-v2.json
- services/api/identity/backup.py
- config/data-contracts.json
- services/api/bsv1/bsv_hq_live_sale.py
- config/modules/supply-sources.example.json
- services/api/identity/api.py
Local handoff archive R537_baseline_handoff.zip contains original R536 ZIP, reconstructed BASELINE_MANIFEST.json, SOURCE_COVERAGE.json and 77 verified source files. It has not been uploaded to GitHub: current connector accepts text/base64 strings but has no direct local binary file input. Treat this archive as private, inspect for secrets before any repository push. Obtain remaining files from exact server or matching Git blobs; never substitute mismatched files. Latest operator verification is summarized in CURRENT_STATE; original latest receipt not recovered. R537 implementation remains NOT_STARTED. Do not use historical BSV_NEXT_BASELINE.zip as latest receipt. See R537_WORK_ORDER.md for execution.
