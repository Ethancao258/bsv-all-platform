-- Candidate additive PostgreSQL 17 migration. Run only under the existing migration
-- runner after schema/owner/ID-domain reconciliation and a fixed-SHA approval.
-- No seed records, no changes to original catalog.product/R/P/M, no public grants.
BEGIN;
CREATE TABLE catalog.knowledge_recipe_revision (
    revision_id uuid PRIMARY KEY,
    legal_entity_id text NOT NULL CHECK (length(legal_entity_id) > 0),
    product_id text NOT NULL CHECK (length(product_id) > 0),
    parent_revision_id uuid,
    source_sha256 text NOT NULL CHECK (source_sha256 ~ '^[a-f0-9]{64}$'),
    dependency_sha256 text NOT NULL CHECK (dependency_sha256 ~ '^[a-f0-9]{64}$'),
    document jsonb NOT NULL CHECK (jsonb_typeof(document) = 'object'),
    authored_by text NOT NULL,
    reviewed_by text NOT NULL CHECK (reviewed_by <> authored_by),
    approval_ref text NOT NULL CHECK (length(approval_ref) > 0),
    approved_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (legal_entity_id, product_id, revision_id),
    FOREIGN KEY (legal_entity_id, product_id, parent_revision_id)
        REFERENCES catalog.knowledge_recipe_revision(legal_entity_id, product_id, revision_id)
);
CREATE TABLE catalog.knowledge_recipe_head (
    legal_entity_id text NOT NULL,
    product_id text NOT NULL,
    revision_id uuid NOT NULL,
    PRIMARY KEY (legal_entity_id, product_id),
    FOREIGN KEY (legal_entity_id, product_id, revision_id)
        REFERENCES catalog.knowledge_recipe_revision(legal_entity_id, product_id, revision_id)
);
-- Store method availability is specific to the exact approved recipe revision.
-- No record / disabled / expired => no alternative instructions. Not an inventory claim.
CREATE TABLE catalog.knowledge_premix_readiness (
    legal_entity_id text NOT NULL,
    store_id text NOT NULL,
    product_id text NOT NULL,
    revision_id uuid NOT NULL,
    enabled boolean NOT NULL DEFAULT false,
    checked_by text NOT NULL,
    checked_at timestamptz NOT NULL DEFAULT now(),
    valid_until timestamptz NOT NULL,
    evidence_ref text NOT NULL CHECK (length(evidence_ref) > 0),
    PRIMARY KEY (legal_entity_id, store_id, product_id, revision_id),
    CHECK (valid_until > checked_at),
    FOREIGN KEY (legal_entity_id, product_id, revision_id)
        REFERENCES catalog.knowledge_recipe_revision(legal_entity_id, product_id, revision_id)
);
-- item_type and item_id refer to the existing material/semifinished/asset masters.
-- The host must resolve their exact permanent-ID columns and enforce references
-- transactionally, or add actual FKs via domain-specific junction tables.
-- Do not invent IDs or clone the material master.
CREATE TABLE catalog.knowledge_location_revision (
    location_revision_id uuid PRIMARY KEY,
    legal_entity_id text NOT NULL,
    store_id text NOT NULL,
    item_type text NOT NULL CHECK (item_type IN ('M','P','ASSET')),
    item_id text NOT NULL,
    parent_revision_id uuid,
    locations jsonb NOT NULL CHECK (jsonb_typeof(locations) = 'array'),
    verified_by text NOT NULL,
    verified_at timestamptz NOT NULL DEFAULT now(),
    evidence_ref text NOT NULL CHECK (length(evidence_ref) > 0),
    UNIQUE (legal_entity_id, store_id, item_type, item_id, location_revision_id),
    FOREIGN KEY (legal_entity_id, store_id, item_type, item_id, parent_revision_id)
      REFERENCES catalog.knowledge_location_revision(legal_entity_id, store_id, item_type, item_id, location_revision_id)
);
CREATE TABLE catalog.knowledge_location_head (
    legal_entity_id text NOT NULL,
    store_id text NOT NULL,
    item_type text NOT NULL,
    item_id text NOT NULL,
    location_revision_id uuid NOT NULL,
    PRIMARY KEY (legal_entity_id, store_id, item_type, item_id),
    FOREIGN KEY (legal_entity_id, store_id, item_type, item_id, location_revision_id)
      REFERENCES catalog.knowledge_location_revision(legal_entity_id, store_id, item_type, item_id, location_revision_id)
);
-- Reserved future computer-vision proposal queue. Never feeds the active location head.
CREATE TABLE catalog.knowledge_location_observation (
    observation_id uuid PRIMARY KEY,
    legal_entity_id text NOT NULL,
    store_id text NOT NULL,
    capture_batch_id uuid NOT NULL,
    captured_at timestamptz NOT NULL,
    private_asset_ref text NOT NULL,
    asset_sha256 text NOT NULL CHECK (asset_sha256 ~ '^[a-f0-9]{64}$'),
    model_version text NOT NULL,
    candidate_item_type text CHECK (candidate_item_type IN ('M','P','ASSET')),
    candidate_item_id text,
    proposal jsonb NOT NULL CHECK (jsonb_typeof(proposal) = 'object'),
    confidence numeric CHECK (confidence BETWEEN 0 AND 1),
    status text NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING','ACCEPTED','REJECTED','STALE')),
    reviewed_by text,
    reviewed_at timestamptz,
    CHECK ((status IN ('ACCEPTED','REJECTED')) = (reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL)),
    UNIQUE (legal_entity_id,store_id,capture_batch_id,observation_id)
);
-- Authoritative store/entity and item IDs come from the host. Explicit service roles
-- must be granted minimum SELECT or reviewed worker INSERT/head-update permissions
-- by the host migration, never blanket grants to the web process.
REVOKE ALL ON catalog.knowledge_recipe_revision, catalog.knowledge_recipe_head,
 catalog.knowledge_premix_readiness, catalog.knowledge_location_revision,
 catalog.knowledge_location_head, catalog.knowledge_location_observation FROM PUBLIC;
COMMIT;
