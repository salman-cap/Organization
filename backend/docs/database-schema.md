# Database schema

Generated from the SQLAlchemy model metadata. Re-run `python -m scripts.generate_schema_docs` after model changes.

The initial BE-2 schema covers identity, taxonomy, shared media/settings, and append-only audit records. Content and inquiry tables are added by their planned follow-up phases.

## `audit_logs`

| Column | Type | Constraints / defaults |
|---|---|---|
| `id` | `UUID` | PK, NOT NULL, database-generated |
| `actor_id` | `UUID` | - |
| `action` | `VARCHAR(120)` | NOT NULL |
| `entity_type` | `VARCHAR(120)` | NOT NULL |
| `entity_id` | `UUID` | - |
| `metadata` | `JSONB` | - |
| `ip` | `INET` | - |
| `user_agent` | `VARCHAR(255)` | - |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |

Indexes: `ix_audit_logs_actor_id`, `ix_audit_logs_created_at`, `ix_audit_logs_entity`.

## `media_assets`

| Column | Type | Constraints / defaults |
|---|---|---|
| `id` | `UUID` | PK, NOT NULL, database-generated |
| `storage_key` | `VARCHAR(512)` | unique, NOT NULL |
| `original_filename` | `VARCHAR(255)` | NOT NULL |
| `mime_type` | `VARCHAR(127)` | NOT NULL |
| `size_bytes` | `INTEGER` | NOT NULL |
| `width` | `INTEGER` | - |
| `height` | `INTEGER` | - |
| `sha256` | `CHAR(64)` | - |
| `alt_text` | `VARCHAR(500)` | - |
| `kind` | `VARCHAR(32)` | NOT NULL, default `other` |
| `uploaded_by` | `UUID` | - |
| `variants` | `JSONB` | - |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |

Checks:
- `ck_media_assets_width_positive`: `width IS NULL OR width > 0`
- `ck_media_assets_height_positive`: `height IS NULL OR height > 0`
- `ck_media_assets_kind`: `kind IN ('project', 'product', 'company', 'blog', 'logo', 'other')`
- `ck_media_assets_size_positive`: `size_bytes > 0`

Indexes: `ix_media_assets_kind`, `ix_media_assets_sha256`.

## `one_time_tokens`

| Column | Type | Constraints / defaults |
|---|---|---|
| `id` | `UUID` | PK, NOT NULL, database-generated |
| `user_id` | `UUID` | NOT NULL |
| `purpose` | `VARCHAR(32)` | NOT NULL |
| `token_hash` | `VARCHAR(255)` | unique, NOT NULL |
| `expires_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL |
| `used_at` | `TIMESTAMP WITH TIME ZONE` | - |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |

Checks:
- `ck_one_time_tokens_purpose`: `purpose IN ('invite', 'reset')`

Indexes: `ix_one_time_tokens_user_id`.

## `permissions`

| Column | Type | Constraints / defaults |
|---|---|---|
| `id` | `UUID` | PK, NOT NULL, database-generated |
| `key` | `VARCHAR(128)` | unique, NOT NULL |
| `description` | `TEXT` | - |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |

## `project_categories`

| Column | Type | Constraints / defaults |
|---|---|---|
| `id` | `UUID` | PK, NOT NULL, database-generated |
| `name` | `VARCHAR(120)` | unique, NOT NULL |
| `slug` | `VARCHAR(140)` | unique, NOT NULL |
| `sort_order` | `INTEGER` | NOT NULL, default `0` |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |

## `refresh_tokens`

| Column | Type | Constraints / defaults |
|---|---|---|
| `id` | `UUID` | PK, NOT NULL, database-generated |
| `user_id` | `UUID` | NOT NULL |
| `family_id` | `UUID` | NOT NULL |
| `family_expires_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL |
| `token_hash` | `VARCHAR(255)` | unique, NOT NULL |
| `expires_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL |
| `revoked_at` | `TIMESTAMP WITH TIME ZONE` | - |
| `replaced_by_id` | `UUID` | - |
| `user_agent` | `VARCHAR(255)` | - |
| `ip` | `INET` | - |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |

Indexes: `ix_refresh_tokens_family_id`, `ix_refresh_tokens_user_id`.

## `role_permissions`

| Column | Type | Constraints / defaults |
|---|---|---|
| `role_id` | `UUID` | PK, NOT NULL |
| `permission_id` | `UUID` | PK, NOT NULL |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |

## `roles`

| Column | Type | Constraints / defaults |
|---|---|---|
| `id` | `UUID` | PK, NOT NULL, database-generated |
| `key` | `VARCHAR(64)` | unique, NOT NULL |
| `name` | `VARCHAR(120)` | NOT NULL |
| `description` | `TEXT` | - |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |

## `site_settings`

| Column | Type | Constraints / defaults |
|---|---|---|
| `key` | `VARCHAR(80)` | PK, NOT NULL |
| `value` | `JSONB` | NOT NULL |
| `updated_by` | `UUID` | - |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |

## `technologies`

| Column | Type | Constraints / defaults |
|---|---|---|
| `id` | `UUID` | PK, NOT NULL, database-generated |
| `name` | `VARCHAR(120)` | unique, NOT NULL |
| `slug` | `VARCHAR(140)` | unique, NOT NULL |
| `technology_group` | `VARCHAR(32)` | NOT NULL |
| `icon_key` | `VARCHAR(120)` | - |
| `description` | `TEXT` | - |
| `website_url` | `VARCHAR(2048)` | - |
| `is_published` | `BOOLEAN` | NOT NULL, default `true` |
| `sort_order` | `INTEGER` | NOT NULL, default `0` |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |

Checks:
- `ck_technologies_group`: `technology_group IN ('frontend', 'backend', 'mobile', 'database', 'devops', 'cloud', 'ai')`

## `user_roles`

| Column | Type | Constraints / defaults |
|---|---|---|
| `user_id` | `UUID` | PK, NOT NULL |
| `role_id` | `UUID` | PK, NOT NULL |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |

## `users`

| Column | Type | Constraints / defaults |
|---|---|---|
| `id` | `UUID` | PK, NOT NULL, database-generated |
| `email` | `CITEXT` | unique, NOT NULL |
| `password_hash` | `VARCHAR(255)` | NOT NULL |
| `full_name` | `VARCHAR(255)` | NOT NULL |
| `is_active` | `BOOLEAN` | NOT NULL, default `true` |
| `failed_login_count` | `INTEGER` | NOT NULL, default `0` |
| `locked_until` | `TIMESTAMP WITH TIME ZONE` | - |
| `last_login_at` | `TIMESTAMP WITH TIME ZONE` | - |
| `must_change_password` | `BOOLEAN` | NOT NULL, default `false` |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |

## Operational notes

- UUID identifiers use `uuid.uuid4()` in the ORM and `gen_random_uuid()` in PostgreSQL migrations.
- Timestamps are timezone-aware; `updated_at` is maintained by SQLAlchemy on update.
- PostgreSQL uses `CITEXT`, `INET`, and `JSONB`; SQLite type variants are available for isolated model tests.
- Migration `0003_audit` adds a PostgreSQL trigger rejecting `UPDATE` and `DELETE` on `audit_logs`.
