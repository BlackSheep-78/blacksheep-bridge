-- Additive DEV-only OAuth refresh-token migration.
-- Select and independently verify the DEV OAuth schema before executing.
-- Keep BRIDGE_OAUTH_REFRESH_ENABLED unset (or 0) during migration.
-- Does not change existing oauth_codes, oauth_tokens, or any existing bearer.
-- MySQL DDL commits implicitly; verify the entire schema before activation.
-- IF NOT EXISTS permits a rerun but does not validate existing table definitions.

CREATE TABLE IF NOT EXISTS oauth_code_scopes (
    code_hash CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    scope VARCHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    PRIMARY KEY (code_hash)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS oauth_refresh_families (
    family_id CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    client_id VARCHAR(255) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL,
    subject VARCHAR(255) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL,
    expires_at BIGINT UNSIGNED NOT NULL,
    revoked_at BIGINT UNSIGNED NULL,
    PRIMARY KEY (family_id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS oauth_refresh_tokens (
    token_hash CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    family_id CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    used_at BIGINT UNSIGNED NULL,
    PRIMARY KEY (token_hash),
    KEY idx_refresh_tokens_family (family_id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS oauth_refresh_access (
    token_hash CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    family_id CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    PRIMARY KEY (token_hash),
    KEY idx_refresh_access_family (family_id)
) ENGINE=InnoDB;

-- Verify definitions (including engine, indexes, nullability and collation)
-- after running the migration. Existing mismatched tables must be investigated,
-- not silently replaced or dropped.
SHOW CREATE TABLE oauth_code_scopes;
SHOW CREATE TABLE oauth_refresh_families;
SHOW CREATE TABLE oauth_refresh_tokens;
SHOW CREATE TABLE oauth_refresh_access;
