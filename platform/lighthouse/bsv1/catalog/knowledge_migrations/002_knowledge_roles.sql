-- Apply after the recovered 001 under the same approved central PG owner.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'bsv_all_prod' OR current_setting('server_version_num')::int/10000<>17
 OR to_regclass('catalog.knowledge_recipe_head') IS NULL
 OR to_regclass('catalog.active_content') IS NULL
 THEN RAISE EXCEPTION 'registered knowledge migration required'; END IF;
END $$;
CREATE TABLE audit.knowledge_activation_event (
 draft_id text NOT NULL CHECK(draft_id ~ '^[0-9a-f]{32}$'),
 event_type text NOT NULL,
 legal_entity_id text NOT NULL, store_id text,
 actor text NOT NULL, revision_id uuid NOT NULL,
 evidence jsonb NOT NULL CHECK(jsonb_typeof(evidence)='object'),
 occurred_at timestamptz NOT NULL DEFAULT now(),
 PRIMARY KEY(draft_id,event_type)
);
REVOKE ALL ON audit.knowledge_activation_event FROM PUBLIC;
GRANT INSERT,SELECT ON audit.knowledge_activation_event TO bsv_catalog_importer;
GRANT SELECT,INSERT ON catalog.knowledge_recipe_revision,catalog.knowledge_location_revision TO bsv_catalog_importer;
GRANT SELECT,INSERT,UPDATE ON catalog.knowledge_recipe_head,catalog.knowledge_location_head,catalog.knowledge_premix_readiness TO bsv_catalog_importer;
GRANT SELECT ON catalog.knowledge_recipe_revision,catalog.knowledge_recipe_head,catalog.knowledge_location_revision,catalog.knowledge_location_head,catalog.knowledge_premix_readiness TO bsv_catalog_confidential_reader;
GRANT USAGE ON SCHEMA core TO bsv_catalog_confidential_reader;
GRANT SELECT(store_id,store_name_zh,_source_sha256) ON core.store TO bsv_catalog_confidential_reader;
GRANT SELECT(name_en,recipe_text,prep_steps_full,glassware,prep_note_extra,allergen,recipe_version,content_review_status,final_image_file,image_review_second) ON catalog.product TO bsv_catalog_confidential_reader;
GRANT SELECT(recipe_text,prep_steps_full,package_qty,package_unit,shelf_life,storage_condition,sop_version) ON catalog.semifinished TO bsv_catalog_confidential_reader;
GRANT SELECT(identity_role,spec_qty,spec_unit,review_status,operating_status,store_id) ON catalog.material TO bsv_catalog_confidential_reader;
GRANT SELECT(approval_status_raw,business_approval_status,bundle_contents,execution_condition) ON catalog.bundle TO bsv_catalog_confidential_reader;
GRANT SELECT(input_qty,input_unit,recipe_text_step,prep_steps_full_step,prep_duration_sec,output_note_extra,review_status,_excel_row) ON catalog.recipe_step TO bsv_catalog_confidential_reader;
GRANT SELECT(slot_bundle_id,slot_number,slot_name,quantity,selection_rule,candidate_product_id,fulfillment_constraint,slot_row_id,_source_sha256) ON catalog.bundle_slot TO bsv_catalog_confidential_reader;
COMMIT;
