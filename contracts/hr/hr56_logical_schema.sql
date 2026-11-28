-- HR-56 logical PostgreSQL contract. NOT an approved executable migration.
-- Inspect actual schema/roles/migration ledger and generate official migration in
-- cloudbase/migrations/ (or existing approved runtime identity migration route).
-- No CREATE DATABASE, no duplicate identity masters, no grants or production DDL here.
-- Existing bsv_identity_people.tr_code and bsv_identity_engagements.id are historical
-- verified names; check actual production metadata before applying.
CREATE TABLE hr_contract_template (
    template_code text PRIMARY KEY,
    title text NOT NULL,
    active boolean NOT NULL DEFAULT false,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE hr_contract_template_version (
    template_code text NOT NULL REFERENCES hr_contract_template(template_code),
    version_no integer NOT NULL CHECK (version_no > 0),
    content_key text NOT NULL,
    html_artifact_key text NOT NULL,
    html_sha256 char(64) NOT NULL CHECK (html_sha256 ~ '^[0-9a-f]{64}$'),
    registry_sha256 char(64) NOT NULL CHECK (registry_sha256 ~ '^[0-9a-f]{64}$'),
    status text NOT NULL CHECK (status IN ('DRAFT','APPROVED','RETIRED')),
    approved_by text,
    approved_at timestamptz,
    PRIMARY KEY(template_code,version_no)
);
CREATE TABLE hr_contract_field (
    field_key text PRIMARY KEY,
    value_type text NOT NULL,
    sensitivity text NOT NULL CHECK (sensitivity IN ('NORMAL','PERSONAL','SENSITIVE'))
);
CREATE TABLE hr_contract_binding (
    template_code text NOT NULL,
    version_no integer NOT NULL,
    binding_id text NOT NULL,
    field_key text NOT NULL REFERENCES hr_contract_field(field_key),
    rule_json jsonb NOT NULL,
    PRIMARY KEY(template_code,version_no,binding_id),
    FOREIGN KEY(template_code,version_no) REFERENCES hr_contract_template_version(template_code,version_no)
);
CREATE TABLE hr_contract_instance (
    contract_id uuid PRIMARY KEY,
    legal_entity_id text NOT NULL,
    tr_code varchar(7) NOT NULL REFERENCES bsv_identity_people(tr_code) ON DELETE RESTRICT,
    engagement_id varchar(36) REFERENCES bsv_identity_engagements(id) ON DELETE RESTRICT,
    store_id text,
    template_code text NOT NULL,
    version_no integer NOT NULL,
    supersedes_contract_id uuid REFERENCES hr_contract_instance(contract_id) ON DELETE RESTRICT,
    state text NOT NULL CHECK (state IN ('DRAFT','REVIEW','APPROVED','ISSUING','AWAITING_SIGNATURE','SIGNED_PENDING_ARCHIVE','ARCHIVED','DECLINED','CANCELLED','EXPIRED')),
    channel text CHECK(channel IN ('PAPER','ESIGN')),
    revision integer NOT NULL DEFAULT 1 CHECK(revision > 0),
    created_by text NOT NULL,
    approved_by text,
    effective_from date,
    effective_to date,
    draft_artifact_key text,
    issued_artifact_key text,
    issued_sha256 char(64) CHECK (issued_sha256 ~ '^[0-9a-f]{64}$'),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY(template_code,version_no) REFERENCES hr_contract_template_version(template_code,version_no),
    CHECK(effective_to IS NULL OR effective_from IS NULL OR effective_to >= effective_from),
    CHECK(approved_by IS NULL OR approved_by <> created_by),
    CHECK(state NOT IN ('ISSUING','AWAITING_SIGNATURE','SIGNED_PENDING_ARCHIVE','ARCHIVED') OR
          (channel IS NOT NULL AND issued_artifact_key IS NOT NULL AND issued_sha256 IS NOT NULL))
);
CREATE INDEX hr_contract_person_idx ON hr_contract_instance(tr_code,legal_entity_id,state);
CREATE TABLE hr_contract_artifact (
    artifact_id uuid PRIMARY KEY,
    contract_id uuid NOT NULL REFERENCES hr_contract_instance(contract_id) ON DELETE RESTRICT,
    kind text NOT NULL CHECK(kind IN ('ISSUED_PDF','SIGNED_PDF','EVIDENCE','PAPER_SCAN','DELIVERY_RECEIPT','MAIL_RECORD','VERIFICATION_REPORT')),
    private_object_key text NOT NULL UNIQUE,
    sha256 char(64) NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE hr_contract_signing (
    contract_id uuid PRIMARY KEY REFERENCES hr_contract_instance(contract_id) ON DELETE RESTRICT,
    provider text NOT NULL,
    flow_id text,
    request_key uuid NOT NULL UNIQUE,
    last_verified_at timestamptz,
    provider_status text,
    UNIQUE(provider,flow_id)
);
CREATE TABLE hr_contract_event (
    event_id uuid PRIMARY KEY,
    contract_id uuid NOT NULL REFERENCES hr_contract_instance(contract_id) ON DELETE RESTRICT,
    event_type text NOT NULL,
    actor_subject text NOT NULL,
    idempotency_key text NOT NULL,
    request_digest char(64) NOT NULL CHECK(request_digest ~ '^[0-9a-f]{64}$'),
    old_state text,
    new_state text,
    occurred_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE(contract_id,actor_subject,idempotency_key)
);
-- Required implementation constraints (not satisfied by this logical DDL alone):
-- Lock contract row for transitions; verify engagement.tr_code/legal_entity_id,
-- organization scope and current grants server-side; nullable engagement is for
-- pre-employment documents, not a second workforce identity.
-- Immutable approved template bytes, issued snapshot and archived artifacts;
-- prohibit UPDATE/DELETE of evidence/audit using approved role/trigger policies.
-- Provider outbox/reconciliation and audit event must use existing event infrastructure;
-- add local inbox/outbox only if actual platform lacks it. No plaintext identity
-- documents, biometric data or addresses in event payloads. Store private encrypted
-- draft snapshot and mail details; separate access and retention.
