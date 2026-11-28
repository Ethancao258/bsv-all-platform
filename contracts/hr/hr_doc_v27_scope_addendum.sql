-- CANDIDATE ONLY. Review actual schema/role/ledger. No automatic execution.
-- Base is private V2.7 integration/001_hr_doc.sql; never old hr56 logical schema.
BEGIN;
ALTER TABLE hr_doc.participant ADD CONSTRAINT hr_doc_participant_identity_fk FOREIGN KEY (person_id) REFERENCES public.bsv_identity_people(tr_code) ON DELETE RESTRICT;
DO $$ DECLARE t text; BEGIN
 FOREACH t IN ARRAY ARRAY['release','packet','participant','event','operation_receipt','snapshot','artifact','delivery_outbox'] LOOP
 EXECUTE format('ALTER TABLE hr_doc.%I ENABLE ROW LEVEL SECURITY',t);
 EXECUTE format('ALTER TABLE hr_doc.%I FORCE ROW LEVEL SECURITY',t);
 EXECUTE format('CREATE POLICY hr_doc_tenant_guard ON hr_doc.%I USING (tenant_id = current_setting(''bsv.hr_tenant'',true)) WITH CHECK (tenant_id = current_setting(''bsv.hr_tenant'',true))',t);
 END LOOP;
END $$;
-- Runtime must not be owner or BYPASSRLS; explicit least-privilege grants separately approved.
COMMIT;
