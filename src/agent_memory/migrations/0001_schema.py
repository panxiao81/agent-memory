"""v1 schema: profiles, episodes, memories with provenance and validity, embeddings, events."""

from yoyo import step

steps = [
    step(
        """
        CREATE EXTENSION IF NOT EXISTS vector;
        CREATE EXTENSION IF NOT EXISTS btree_gist;
        CREATE EXTENSION IF NOT EXISTS pgroonga;
        """
    ),
    step(
        """
        CREATE TABLE profile (
          id          text PRIMARY KEY,
          description text NOT NULL
        );
        INSERT INTO profile (id, description) VALUES
          ('coding', '编码与 homelab 运维'),
          ('personal', '个人生活');
        """
    ),
    step(
        """
        CREATE TYPE memory_kind   AS ENUM ('user', 'feedback', 'project', 'reference');
        CREATE TYPE memory_status AS ENUM ('active', 'superseded', 'forgotten');
        CREATE TYPE source_kind   AS ENUM
          ('user_explicit', 'agent_tool', 'extraction', 'consolidation', 'import');
        """
    ),
    step(
        """
        CREATE TABLE episode (
          id         uuid PRIMARY KEY DEFAULT uuidv7(),
          profile_id text NOT NULL REFERENCES profile,
          client     text NOT NULL,
          session_id text NOT NULL,
          at         timestamptz NOT NULL,
          excerpt    text NOT NULL,
          tainted    boolean NOT NULL
        );
        CREATE INDEX episode_pgroonga ON episode USING pgroonga (excerpt);
        """
    ),
    step(
        """
        CREATE TABLE memory (
          id          uuid PRIMARY KEY DEFAULT uuidv7(),
          profile_id  text NOT NULL REFERENCES profile,
          kind        memory_kind NOT NULL,
          subject_key text,
          content     text NOT NULL CHECK (length(content) BETWEEN 1 AND 2000),
          tags        text[] NOT NULL DEFAULT '{}',
          pinned      boolean NOT NULL DEFAULT false,
          status      memory_status NOT NULL,
          valid       tstzrange NOT NULL DEFAULT tstzrange(now(), NULL),
          expires_at  timestamptz,
          created_at  timestamptz NOT NULL DEFAULT now(),
          retired_at  timestamptz,
          supersedes  uuid REFERENCES memory,
          source_kind source_kind NOT NULL,
          source_ref  jsonb NOT NULL,
          actor       text NOT NULL,
          tainted     boolean NOT NULL,
          CHECK ((status = 'active') = (retired_at IS NULL)),
          -- Deliberately not keyed by profile: one current value per subject, whichever
          -- profile it was filed under (ADR 0001: profiles are labels, not boundaries).
          CONSTRAINT memory_one_current_value_per_subject
            EXCLUDE USING gist (subject_key WITH =, valid WITH &&)
            WHERE (status = 'active' AND subject_key IS NOT NULL)
        );
        CREATE INDEX memory_pgroonga ON memory USING pgroonga (content);
        CREATE INDEX memory_active_subject ON memory (subject_key) WHERE status = 'active';
        """
    ),
    step(
        """
        CREATE TABLE memory_embedding (
          memory_id uuid NOT NULL REFERENCES memory ON DELETE CASCADE,
          model     text NOT NULL,
          embedding halfvec(1024) NOT NULL,
          PRIMARY KEY (memory_id, model)
        );
        CREATE INDEX memory_embedding_hnsw
          ON memory_embedding USING hnsw (embedding halfvec_cosine_ops);
        """
    ),
    step(
        """
        CREATE TABLE memory_event (
          id        bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
          memory_id uuid NOT NULL REFERENCES memory ON DELETE CASCADE,
          op        text NOT NULL CHECK (op IN
                    ('create', 'supersede', 'invalidate', 'forget', 'expire', 'restore')),
          batch_id  uuid,
          actor     text NOT NULL,
          reason    text,
          before    jsonb,
          after     jsonb,
          restores  bigint REFERENCES memory_event,
          at        timestamptz NOT NULL DEFAULT now(),
          CHECK ((op = 'restore') = (restores IS NOT NULL))
        );
        CREATE INDEX memory_event_memory ON memory_event (memory_id, id);
        CREATE INDEX memory_event_batch ON memory_event (batch_id) WHERE batch_id IS NOT NULL;
        CREATE INDEX memory_event_at ON memory_event (at);

        -- Append-only: history is the undo log. Purge (admin) deletes, nothing updates.
        CREATE FUNCTION memory_event_is_append_only() RETURNS trigger
          LANGUAGE plpgsql AS $$
          BEGIN
            RAISE EXCEPTION 'memory_event is append-only';
          END $$;
        CREATE TRIGGER memory_event_no_update BEFORE UPDATE ON memory_event
          FOR EACH ROW EXECUTE FUNCTION memory_event_is_append_only();
        """
    ),
]
