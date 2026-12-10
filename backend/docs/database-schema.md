# Database schema

Generated from the SQLAlchemy model metadata. Re-run `python -m scripts.generate_schema_docs` after model changes.

The complete BE-2 schema: identity, taxonomy, shared media/settings, append-only audit records, public content (projects, case studies, services, products, updates, blog, testimonials, team) and private inquiries.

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

## `blog_categories`

| Column | Type | Constraints / defaults |
|---|---|---|
| `name` | `VARCHAR(120)` | unique, NOT NULL |
| `slug` | `VARCHAR(140)` | unique, NOT NULL |
| `id` | `UUID` | PK, NOT NULL, database-generated |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |

## `blog_posts`

| Column | Type | Constraints / defaults |
|---|---|---|
| `title` | `VARCHAR(250)` | NOT NULL |
| `excerpt` | `TEXT` | - |
| `body` | `TEXT` | - |
| `cover_media_id` | `UUID` | - |
| `author_id` | `UUID` | NOT NULL |
| `category_id` | `UUID` | - |
| `reading_minutes` | `INTEGER` | - |
| `search` | `TSVECTOR` | database-generated |
| `id` | `UUID` | PK, NOT NULL, database-generated |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |
| `slug` | `VARCHAR(200)` | unique, NOT NULL |
| `published_at` | `TIMESTAMP WITH TIME ZONE` | - |
| `publication_state` | `VARCHAR(20)` | NOT NULL, default `draft` |
| `visibility` | `VARCHAR(20)` | NOT NULL, default `private` |
| `published_by` | `UUID` | - |
| `created_by` | `UUID` | - |
| `updated_by` | `UUID` | - |
| `seo_title` | `VARCHAR(255)` | - |
| `seo_description` | `TEXT` | - |
| `og_media_id` | `UUID` | - |

Checks:
- `ck_blog_posts_reading_minutes_positive`: `reading_minutes IS NULL OR reading_minutes > 0`

Indexes: `ix_blog_posts_author_id`, `ix_blog_posts_category_id`, `ix_blog_posts_public`, `ix_blog_posts_search`.

## `case_studies`

| Column | Type | Constraints / defaults |
|---|---|---|
| `project_id` | `UUID` | unique |
| `title` | `VARCHAR(250)` | NOT NULL |
| `summary` | `TEXT` | - |
| `problem` | `TEXT` | - |
| `challenges` | `TEXT` | - |
| `solution` | `TEXT` | - |
| `architecture_html` | `TEXT` | - |
| `architecture_media_id` | `UUID` | - |
| `process` | `TEXT` | - |
| `features` | `TEXT` | - |
| `id` | `UUID` | PK, NOT NULL, database-generated |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |
| `slug` | `VARCHAR(200)` | unique, NOT NULL |
| `published_at` | `TIMESTAMP WITH TIME ZONE` | - |
| `publication_state` | `VARCHAR(20)` | NOT NULL, default `draft` |
| `visibility` | `VARCHAR(20)` | NOT NULL, default `private` |
| `published_by` | `UUID` | - |
| `created_by` | `UUID` | - |
| `updated_by` | `UUID` | - |
| `seo_title` | `VARCHAR(255)` | - |
| `seo_description` | `TEXT` | - |
| `og_media_id` | `UUID` | - |

Indexes: `ix_case_studies_public`.

## `case_study_media`

| Column | Type | Constraints / defaults |
|---|---|---|
| `case_study_id` | `UUID` | NOT NULL |
| `media_id` | `UUID` | NOT NULL |
| `kind` | `VARCHAR(20)` | NOT NULL, default `screenshot` |
| `caption` | `VARCHAR(500)` | - |
| `alt_text` | `VARCHAR(500)` | - |
| `sort_order` | `INTEGER` | NOT NULL, default `0` |
| `id` | `UUID` | PK, NOT NULL, database-generated |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |

Checks:
- `ck_case_study_media_kind`: `kind IN ('screenshot', 'architecture')`

Indexes: `ix_case_study_media_case_study_id`, `ix_case_study_media_media_id`.

## `case_study_related_projects`

| Column | Type | Constraints / defaults |
|---|---|---|
| `case_study_id` | `UUID` | PK, NOT NULL |
| `project_id` | `UUID` | PK, NOT NULL |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |

## `case_study_results`

| Column | Type | Constraints / defaults |
|---|---|---|
| `case_study_id` | `UUID` | NOT NULL |
| `label` | `VARCHAR(200)` | NOT NULL |
| `value_text` | `VARCHAR(200)` | NOT NULL |
| `evidence_note` | `TEXT` | NOT NULL |
| `verified_by` | `UUID` | - |
| `verified_at` | `TIMESTAMP WITH TIME ZONE` | - |
| `client_approved` | `BOOLEAN` | NOT NULL, default `false` |
| `sort_order` | `INTEGER` | NOT NULL, default `0` |
| `id` | `UUID` | PK, NOT NULL, database-generated |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |

Checks:
- `ck_case_study_results_evidence_present`: `length(trim(evidence_note)) > 0`

Indexes: `ix_case_study_results_case_study_id`.

## `inquiries`

| Column | Type | Constraints / defaults |
|---|---|---|
| `reference_code` | `VARCHAR(32)` | unique, NOT NULL |
| `full_name` | `VARCHAR(200)` | NOT NULL |
| `email` | `VARCHAR(320)` | NOT NULL |
| `phone` | `VARCHAR(50)` | - |
| `company` | `VARCHAR(200)` | - |
| `project_type` | `VARCHAR(30)` | NOT NULL |
| `budget_range` | `VARCHAR(100)` | - |
| `description` | `TEXT` | NOT NULL |
| `preferred_contact` | `VARCHAR(20)` | NOT NULL, default `email` |
| `status` | `VARCHAR(20)` | NOT NULL, default `new` |
| `assigned_to` | `UUID` | - |
| `consent_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL |
| `ip_hash` | `VARCHAR(128)` | - |
| `user_agent` | `VARCHAR(255)` | - |
| `spam_score` | `NUMERIC(5, 2)` | - |
| `source_page` | `VARCHAR(2048)` | - |
| `id` | `UUID` | PK, NOT NULL, database-generated |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |

Checks:
- `ck_inquiries_preferred_contact`: `preferred_contact IN ('email', 'phone', 'whatsapp')`
- `ck_inquiries_project_type`: `project_type IN ('new_website', 'web_application', 'android_application', 'complete_product', 'bug_fixing', 'feature_enhancement', 'monthly_maintenance', 'other')`
- `ck_inquiries_status`: `status IN ('new', 'reviewed', 'contacted', 'proposal_sent', 'in_discussion', 'converted', 'closed')`
- `ck_inquiries_description_min_length`: `length(description) >= 30`

Indexes: `ix_inquiries_assigned_to`, `ix_inquiries_email_lower`, `ix_inquiries_status_created_at`.

## `inquiry_attachments`

| Column | Type | Constraints / defaults |
|---|---|---|
| `inquiry_id` | `UUID` | NOT NULL |
| `storage_key` | `VARCHAR(512)` | unique, NOT NULL |
| `original_name` | `VARCHAR(255)` | NOT NULL |
| `mime_type` | `VARCHAR(127)` | NOT NULL |
| `size_bytes` | `INTEGER` | NOT NULL |
| `sha256` | `CHAR(64)` | - |
| `scan_status` | `VARCHAR(20)` | NOT NULL, default `pending` |
| `id` | `UUID` | PK, NOT NULL, database-generated |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |

Checks:
- `ck_inquiry_attachments_size_positive`: `size_bytes > 0`
- `ck_inquiry_attachments_scan_status`: `scan_status IN ('pending', 'clean', 'infected', 'skipped')`

Indexes: `ix_inquiry_attachments_inquiry_id`.

## `inquiry_notes`

| Column | Type | Constraints / defaults |
|---|---|---|
| `inquiry_id` | `UUID` | NOT NULL |
| `author_id` | `UUID` | NOT NULL |
| `body` | `TEXT` | NOT NULL |
| `id` | `UUID` | PK, NOT NULL, database-generated |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |

Indexes: `ix_inquiry_notes_inquiry_id`.

## `inquiry_status_history`

| Column | Type | Constraints / defaults |
|---|---|---|
| `inquiry_id` | `UUID` | NOT NULL |
| `from_status` | `VARCHAR(20)` | - |
| `to_status` | `VARCHAR(20)` | NOT NULL |
| `changed_by` | `UUID` | - |
| `changed_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |
| `id` | `UUID` | PK, NOT NULL, database-generated |

Checks:
- `ck_inquiry_status_history_from_status`: `from_status IS NULL OR from_status IN ('new', 'reviewed', 'contacted', 'proposal_sent', 'in_discussion', 'converted', 'closed')`
- `ck_inquiry_status_history_to_status`: `to_status IN ('new', 'reviewed', 'contacted', 'proposal_sent', 'in_discussion', 'converted', 'closed')`

Indexes: `ix_inquiry_status_history_inquiry_id`.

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
- `ck_media_assets_kind`: `kind IN ('project', 'product', 'company', 'blog', 'logo', 'other')`
- `ck_media_assets_size_positive`: `size_bytes > 0`
- `ck_media_assets_height_positive`: `height IS NULL OR height > 0`

Indexes: `ix_media_assets_kind`, `ix_media_assets_sha256`.

## `milestones`

| Column | Type | Constraints / defaults |
|---|---|---|
| `project_id` | `UUID` | - |
| `product_id` | `UUID` | - |
| `title` | `VARCHAR(250)` | NOT NULL |
| `state` | `VARCHAR(20)` | NOT NULL, default `planned` |
| `is_public` | `BOOLEAN` | NOT NULL, default `true` |
| `sort_order` | `INTEGER` | NOT NULL, default `0` |
| `id` | `UUID` | PK, NOT NULL, database-generated |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |

Checks:
- `ck_milestones_single_owner`: `(project_id IS NULL) <> (product_id IS NULL)`
- `ck_milestones_state`: `state IN ('completed', 'next', 'planned')`

Indexes: `ix_milestones_product_id`, `ix_milestones_project_id`.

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

## `post_tags`

| Column | Type | Constraints / defaults |
|---|---|---|
| `post_id` | `UUID` | PK, NOT NULL |
| `tag_id` | `UUID` | PK, NOT NULL |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |

Indexes: `ix_post_tags_tag_id`.

## `product_features`

| Column | Type | Constraints / defaults |
|---|---|---|
| `product_id` | `UUID` | NOT NULL |
| `title` | `VARCHAR(200)` | NOT NULL |
| `description` | `TEXT` | - |
| `sort_order` | `INTEGER` | NOT NULL, default `0` |
| `id` | `UUID` | PK, NOT NULL, database-generated |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |

Indexes: `ix_product_features_product_id`.

## `product_media`

| Column | Type | Constraints / defaults |
|---|---|---|
| `product_id` | `UUID` | NOT NULL |
| `media_id` | `UUID` | NOT NULL |
| `caption` | `VARCHAR(500)` | - |
| `alt_text` | `VARCHAR(500)` | - |
| `sort_order` | `INTEGER` | NOT NULL, default `0` |
| `id` | `UUID` | PK, NOT NULL, database-generated |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |

Indexes: `ix_product_media_media_id`, `ix_product_media_product_id`.

## `product_technologies`

| Column | Type | Constraints / defaults |
|---|---|---|
| `product_id` | `UUID` | PK, NOT NULL |
| `technology_id` | `UUID` | PK, NOT NULL |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |

## `products`

| Column | Type | Constraints / defaults |
|---|---|---|
| `name` | `VARCHAR(200)` | NOT NULL |
| `tagline` | `VARCHAR(300)` | - |
| `description` | `TEXT` | - |
| `category` | `VARCHAR(120)` | - |
| `status` | `VARCHAR(30)` | NOT NULL, default `in_development` |
| `release_date` | `DATE` | - |
| `website_url` | `VARCHAR(2048)` | - |
| `docs_url` | `VARCHAR(2048)` | - |
| `logo_media_id` | `UUID` | - |
| `id` | `UUID` | PK, NOT NULL, database-generated |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |
| `slug` | `VARCHAR(200)` | unique, NOT NULL |
| `published_at` | `TIMESTAMP WITH TIME ZONE` | - |
| `publication_state` | `VARCHAR(20)` | NOT NULL, default `draft` |
| `visibility` | `VARCHAR(20)` | NOT NULL, default `private` |
| `published_by` | `UUID` | - |
| `created_by` | `UUID` | - |
| `updated_by` | `UUID` | - |
| `seo_title` | `VARCHAR(255)` | - |
| `seo_description` | `TEXT` | - |
| `og_media_id` | `UUID` | - |

Checks:
- `ck_products_status`: `status IN ('in_development', 'beta', 'released', 'maintenance', 'discontinued')`

Indexes: `ix_products_public`.

## `project_categories`

| Column | Type | Constraints / defaults |
|---|---|---|
| `id` | `UUID` | PK, NOT NULL, database-generated |
| `name` | `VARCHAR(120)` | unique, NOT NULL |
| `slug` | `VARCHAR(140)` | unique, NOT NULL |
| `sort_order` | `INTEGER` | NOT NULL, default `0` |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |

## `project_media`

| Column | Type | Constraints / defaults |
|---|---|---|
| `project_id` | `UUID` | NOT NULL |
| `media_id` | `UUID` | NOT NULL |
| `role` | `VARCHAR(20)` | NOT NULL, default `screenshot` |
| `caption` | `VARCHAR(500)` | - |
| `alt_text` | `VARCHAR(500)` | - |
| `sort_order` | `INTEGER` | NOT NULL, default `0` |
| `id` | `UUID` | PK, NOT NULL, database-generated |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |

Checks:
- `ck_project_media_role`: `role IN ('screenshot')`

Indexes: `ix_project_media_media_id`, `ix_project_media_project_id`.

## `project_points`

| Column | Type | Constraints / defaults |
|---|---|---|
| `project_id` | `UUID` | NOT NULL |
| `kind` | `VARCHAR(20)` | NOT NULL |
| `body` | `TEXT` | NOT NULL |
| `sort_order` | `INTEGER` | NOT NULL, default `0` |
| `id` | `UUID` | PK, NOT NULL, database-generated |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |

Checks:
- `ck_project_points_kind`: `kind IN ('objective', 'challenge', 'solution', 'feature')`

Indexes: `ix_project_points_project_id`.

## `project_technologies`

| Column | Type | Constraints / defaults |
|---|---|---|
| `project_id` | `UUID` | PK, NOT NULL |
| `technology_id` | `UUID` | PK, NOT NULL |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |

## `projects`

| Column | Type | Constraints / defaults |
|---|---|---|
| `name` | `VARCHAR(200)` | NOT NULL |
| `short_description` | `VARCHAR(160)` | - |
| `description` | `TEXT` | - |
| `category_id` | `UUID` | NOT NULL |
| `lifecycle_status` | `VARCHAR(40)` | NOT NULL, default `planned` |
| `started_on` | `DATE` | - |
| `completed_on` | `DATE` | - |
| `client_name` | `VARCHAR(200)` | - |
| `client_display_name` | `VARCHAR(200)` | - |
| `show_client` | `BOOLEAN` | NOT NULL, default `false` |
| `industry` | `VARCHAR(120)` | - |
| `live_url` | `VARCHAR(2048)` | - |
| `repo_url` | `VARCHAR(2048)` | - |
| `is_featured` | `BOOLEAN` | NOT NULL, default `false` |
| `cover_media_id` | `UUID` | - |
| `thumbnail_media_id` | `UUID` | - |
| `search` | `TSVECTOR` | database-generated |
| `id` | `UUID` | PK, NOT NULL, database-generated |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |
| `slug` | `VARCHAR(200)` | unique, NOT NULL |
| `published_at` | `TIMESTAMP WITH TIME ZONE` | - |
| `publication_state` | `VARCHAR(20)` | NOT NULL, default `draft` |
| `visibility` | `VARCHAR(20)` | NOT NULL, default `private` |
| `published_by` | `UUID` | - |
| `created_by` | `UUID` | - |
| `updated_by` | `UUID` | - |
| `seo_title` | `VARCHAR(255)` | - |
| `seo_description` | `TEXT` | - |
| `og_media_id` | `UUID` | - |

Checks:
- `ck_projects_dates_ordered`: `completed_on >= started_on`
- `ck_projects_show_client_needs_name`: `NOT show_client OR client_display_name IS NOT NULL`
- `ck_projects_lifecycle_status`: `lifecycle_status IN ('planned', 'in_progress', 'on_hold', 'completed', 'available_for_collaboration')`

Indexes: `ix_projects_category_id`, `ix_projects_public`, `ix_projects_published_at`, `ix_projects_search`.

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

## `service_points`

| Column | Type | Constraints / defaults |
|---|---|---|
| `service_id` | `UUID` | NOT NULL |
| `kind` | `VARCHAR(20)` | NOT NULL |
| `body` | `TEXT` | NOT NULL |
| `sort_order` | `INTEGER` | NOT NULL, default `0` |
| `id` | `UUID` | PK, NOT NULL, database-generated |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |

Checks:
- `ck_service_points_kind`: `kind IN ('problem', 'included', 'process_step')`

Indexes: `ix_service_points_service_id`.

## `service_technologies`

| Column | Type | Constraints / defaults |
|---|---|---|
| `service_id` | `UUID` | PK, NOT NULL |
| `technology_id` | `UUID` | PK, NOT NULL |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |

## `services`

| Column | Type | Constraints / defaults |
|---|---|---|
| `name` | `VARCHAR(200)` | NOT NULL |
| `summary` | `TEXT` | - |
| `description` | `TEXT` | - |
| `icon_key` | `VARCHAR(120)` | - |
| `sort_order` | `INTEGER` | NOT NULL, default `0` |
| `id` | `UUID` | PK, NOT NULL, database-generated |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |
| `slug` | `VARCHAR(200)` | unique, NOT NULL |
| `published_at` | `TIMESTAMP WITH TIME ZONE` | - |
| `publication_state` | `VARCHAR(20)` | NOT NULL, default `draft` |
| `visibility` | `VARCHAR(20)` | NOT NULL, default `private` |
| `published_by` | `UUID` | - |
| `created_by` | `UUID` | - |
| `updated_by` | `UUID` | - |
| `seo_title` | `VARCHAR(255)` | - |
| `seo_description` | `TEXT` | - |
| `og_media_id` | `UUID` | - |

Indexes: `ix_services_public`, `ix_services_sort_order`.

## `site_settings`

| Column | Type | Constraints / defaults |
|---|---|---|
| `key` | `VARCHAR(80)` | PK, NOT NULL |
| `value` | `JSONB` | NOT NULL |
| `updated_by` | `UUID` | - |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |

## `tags`

| Column | Type | Constraints / defaults |
|---|---|---|
| `name` | `VARCHAR(80)` | unique, NOT NULL |
| `slug` | `VARCHAR(100)` | unique, NOT NULL |
| `id` | `UUID` | PK, NOT NULL, database-generated |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |

## `team_members`

| Column | Type | Constraints / defaults |
|---|---|---|
| `name` | `VARCHAR(200)` | NOT NULL |
| `role_title` | `VARCHAR(200)` | NOT NULL |
| `bio` | `TEXT` | - |
| `photo_media_id` | `UUID` | - |
| `sort_order` | `INTEGER` | NOT NULL, default `0` |
| `is_published` | `BOOLEAN` | NOT NULL, default `false` |
| `id` | `UUID` | PK, NOT NULL, database-generated |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |

Indexes: `ix_team_members_public`.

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

## `testimonials`

| Column | Type | Constraints / defaults |
|---|---|---|
| `author_name` | `VARCHAR(200)` | NOT NULL |
| `author_role` | `VARCHAR(200)` | - |
| `company` | `VARCHAR(200)` | - |
| `quote` | `TEXT` | NOT NULL |
| `project_id` | `UUID` | - |
| `is_approved` | `BOOLEAN` | NOT NULL, default `false` |
| `approved_by` | `UUID` | - |
| `approved_at` | `TIMESTAMP WITH TIME ZONE` | - |
| `consent_note` | `TEXT` | - |
| `sort_order` | `INTEGER` | NOT NULL, default `0` |
| `id` | `UUID` | PK, NOT NULL, database-generated |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |
| `published_at` | `TIMESTAMP WITH TIME ZONE` | - |
| `publication_state` | `VARCHAR(20)` | NOT NULL, default `draft` |
| `visibility` | `VARCHAR(20)` | NOT NULL, default `private` |
| `published_by` | `UUID` | - |
| `created_by` | `UUID` | - |
| `updated_by` | `UUID` | - |

Checks:
- `ck_testimonials_approval_needs_consent`: `NOT is_approved OR (approved_at IS NOT NULL AND consent_note IS NOT NULL AND length(trim(consent_note)) > 0)`

Indexes: `ix_testimonials_project_id`, `ix_testimonials_public`.

## `updates`

| Column | Type | Constraints / defaults |
|---|---|---|
| `title` | `VARCHAR(250)` | NOT NULL |
| `description` | `TEXT` | - |
| `body` | `TEXT` | - |
| `category` | `VARCHAR(30)` | NOT NULL |
| `cover_media_id` | `UUID` | - |
| `project_id` | `UUID` | - |
| `product_id` | `UUID` | - |
| `id` | `UUID` | PK, NOT NULL, database-generated |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | NOT NULL, default `now()` |
| `slug` | `VARCHAR(200)` | unique, NOT NULL |
| `published_at` | `TIMESTAMP WITH TIME ZONE` | - |
| `publication_state` | `VARCHAR(20)` | NOT NULL, default `draft` |
| `visibility` | `VARCHAR(20)` | NOT NULL, default `private` |
| `published_by` | `UUID` | - |
| `created_by` | `UUID` | - |
| `updated_by` | `UUID` | - |
| `seo_title` | `VARCHAR(255)` | - |
| `seo_description` | `TEXT` | - |
| `og_media_id` | `UUID` | - |

Checks:
- `ck_updates_category`: `category IN ('project_update', 'product_announcement', 'company_news', 'milestone', 'new_service')`

Indexes: `ix_updates_category`, `ix_updates_product_id`, `ix_updates_project_id`, `ix_updates_public`.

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
