# AgentGuard AI — Data Model Specification

Phase 1 establishes the baseline entity schema in PostgreSQL.

## 1. Tables Implemented in Phase 1

### `users`
- `id`: UUID (PK, default `uuid_generate_v4()`)
- `email`: VARCHAR(255) UNIQUE NOT NULL (indexed)
- `hashed_password`: VARCHAR(255) NOT NULL (Argon2id)
- `full_name`: VARCHAR(255) NOT NULL
- `is_active`: BOOLEAN DEFAULT true NOT NULL
- `is_admin`: BOOLEAN DEFAULT false NOT NULL
- `token_version`: INTEGER DEFAULT 1 NOT NULL
- `created_at`: TIMESTAMPTZ DEFAULT now() NOT NULL
- `updated_at`: TIMESTAMPTZ DEFAULT now() NOT NULL

### `projects`
- `id`: UUID (PK)
- `name`: VARCHAR(255) NOT NULL
- `slug`: VARCHAR(255) UNIQUE NOT NULL (indexed)
- `description`: TEXT
- `created_by_user_id`: UUID FK -> `users.id` NOT NULL
- `created_at`: TIMESTAMPTZ DEFAULT now() NOT NULL
- `updated_at`: TIMESTAMPTZ DEFAULT now() NOT NULL

### `project_members`
- `id`: UUID (PK)
- `project_id`: UUID FK -> `projects.id` ON DELETE CASCADE NOT NULL (indexed)
- `user_id`: UUID FK -> `users.id` ON DELETE CASCADE NOT NULL (indexed)
- `role`: VARCHAR(32) NOT NULL (`owner`, `editor`, `viewer`, `admin`)
- `can_approve`: BOOLEAN DEFAULT false NOT NULL
- `created_at`: TIMESTAMPTZ DEFAULT now() NOT NULL
- UNIQUE CONSTRAINT (`project_id`, `user_id`)

### `api_keys`
- `id`: UUID (PK)
- `project_id`: UUID FK -> `projects.id` ON DELETE CASCADE NOT NULL (indexed)
- `name`: VARCHAR(255) NOT NULL
- `key_prefix`: VARCHAR(16) NOT NULL
- `hashed_key`: VARCHAR(64) UNIQUE NOT NULL (indexed, SHA-256)
- `scopes`: JSONB DEFAULT '[]'::jsonb NOT NULL
- `created_by_user_id`: UUID FK -> `users.id` NOT NULL
- `is_active`: BOOLEAN DEFAULT true NOT NULL
- `expires_at`: TIMESTAMPTZ NULL
- `last_used_at`: TIMESTAMPTZ NULL
- `created_at`: TIMESTAMPTZ DEFAULT now() NOT NULL

### `audit_events`
- `id`: UUID (PK)
- `sequence_number`: BIGINT UNIQUE NOT NULL (indexed, sequential)
- `timestamp`: TIMESTAMPTZ DEFAULT now() NOT NULL
- `actor_type`: VARCHAR(64) NOT NULL (`user`, `api_key`, `system`)
- `actor_id`: VARCHAR(255) NOT NULL
- `action`: VARCHAR(128) NOT NULL (indexed)
- `target_type`: VARCHAR(128) NOT NULL
- `target_id`: VARCHAR(255) NULL
- `project_id`: UUID FK -> `projects.id` ON DELETE SET NULL NULL (indexed)
- `payload`: JSONB DEFAULT '{}'::jsonb NOT NULL
- `prev_hash`: VARCHAR(64) NOT NULL
- `event_hash`: VARCHAR(64) NOT NULL

## 2. Integrity and Immutability Triggers

The `audit_events` table is protected by a PostgreSQL trigger function (`block_audit_mutation()`):
```sql
CREATE OR REPLACE FUNCTION block_audit_mutation()
RETURNS TRIGGER AS $$
BEGIN
    RAISE EXCEPTION 'audit_events is append-only: UPDATE and DELETE are prohibited';
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_block_audit_mutation
BEFORE UPDATE OR DELETE ON audit_events
FOR EACH ROW
EXECUTE FUNCTION block_audit_mutation();
```
All UPDATE and DELETE operations against `audit_events` are aborted by the database engine.
