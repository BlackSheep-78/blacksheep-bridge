<?php
declare(strict_types=1);
if (PHP_SAPI !== 'cli') exit(1);
require_once __DIR__ . '/lib/oauth_store.php';
require_once __DIR__ . '/lib/oauth_refresh.php';
function refresh_check(bool $ok, string $message): void {
    if (!$ok) throw new RuntimeException($message);
}
function refresh_test_token(array $response): void {
    refresh_check(($response['token_type'] ?? '') === 'Bearer', 'Expected bearer access token');
    refresh_check(($response['expires_in'] ?? 0) === 3600, 'Access token lifetime changed');
    refresh_check(is_string($response['access_token'] ?? null), 'Access token missing');
    refresh_check(is_string($response['refresh_token'] ?? null), 'Refresh token missing');
    refresh_check(($response['scope'] ?? '') === 'offline_access', 'Offline scope missing');
    refresh_check($response['access_token'] !== $response['refresh_token'], 'Access/refresh tokens must differ');
}
putenv('BRIDGE_OAUTH_REFRESH_ENABLED');
refresh_check(!bridge_oauth_refresh_enabled(), 'Feature must default off');
putenv('BRIDGE_OAUTH_REFRESH_ENABLED=0');
refresh_check(!bridge_oauth_refresh_enabled(), 'Feature explicitly disabled');
putenv('BRIDGE_OAUTH_REFRESH_ENABLED=1');
refresh_check(bridge_oauth_refresh_enabled(), 'Explicit feature enable failed');
refresh_check(bridge_oauth_refresh_scope('') === '', 'Legacy scope must be accepted');
refresh_check(bridge_oauth_refresh_scope('offline_access') === 'offline_access', 'Offline scope must be accepted');
refresh_check(bridge_oauth_refresh_scope('arbitrary') === null, 'Unknown scope accepted');
refresh_check(bridge_oauth_refresh_scope(['offline_access']) === null, 'Non-string scope accepted');
echo "PASS: default-off feature flag and scope validation\n";
if (!in_array('--integration', $argv, true)) exit(0);
// An isolated database is required. Do not pass Bridge's active OAuth database.
$dsn = getenv('BRIDGE_REFRESH_TEST_DSN');
if (!$dsn || !str_starts_with($dsn, 'mysql:') || !preg_match('/(?:^mysql:|;)dbname=bridge_oauth_refresh_test(?:;|$)/D', $dsn)) {
    throw new RuntimeException('Use dedicated MySQL bridge_oauth_refresh_test database');
}
$db = new PDO($dsn, getenv('BRIDGE_REFRESH_TEST_USER') ?: '', getenv('BRIDGE_REFRESH_TEST_PASSWORD') ?: '', [PDO::ATTR_ERRMODE=>PDO::ERRMODE_EXCEPTION, PDO::ATTR_EMULATE_PREPARES=>false, PDO::ATTR_DEFAULT_FETCH_MODE=>PDO::FETCH_ASSOC]);
// Session-local tables shadow any persistent tables and are dropped on disconnect.
$db->exec('CREATE TEMPORARY TABLE oauth_codes (code_hash CHAR(64) PRIMARY KEY, client_id VARCHAR(255) NOT NULL, redirect_uri VARCHAR(2048) NOT NULL, challenge VARCHAR(128) NOT NULL, subject VARCHAR(255) NOT NULL, expires_at BIGINT UNSIGNED NOT NULL) ENGINE=InnoDB');
$db->exec('CREATE TEMPORARY TABLE oauth_tokens (token_hash CHAR(64) PRIMARY KEY, client_id VARCHAR(255) NOT NULL, subject VARCHAR(255) NOT NULL, expires_at BIGINT UNSIGNED NOT NULL) ENGINE=InnoDB');
$sql = file_get_contents(__DIR__ . '/deploy/oauth-refresh-dev.sql');
$sql = preg_replace('/^\s*--[^\r\n]*$/m', '', $sql);
foreach (explode(';', $sql) as $statement) {
    $statement = trim($statement);
    if ($statement === '' || preg_match('/^SHOW CREATE TABLE oauth_(?:code_scopes|refresh_families|refresh_tokens|refresh_access)$/iD', $statement)) continue;
    if (!preg_match('/^CREATE TABLE IF NOT EXISTS oauth_(?:code_scopes|refresh_families|refresh_tokens|refresh_access)\b/i', $statement)) {
        throw new RuntimeException('Unexpected migration statement in test');
    }
    $db->exec(preg_replace('/^CREATE TABLE IF NOT EXISTS/i', 'CREATE TEMPORARY TABLE', $statement));
}
$client = 'refresh-test-client'; $subject = 'refresh-test-subject'; $redirect = 'https://example.invalid/callback';
putenv('BRIDGE_OAUTH_REDIRECT_URIS=' . $redirect);
$verifier = bridge_oauth_random_token();
$challenge = rtrim(strtr(base64_encode(hash('sha256', $verifier, true)), '+/', '-_'), '=');
// Test legacy login with flag off and then with flag on (no offline consent).
foreach (['0', '1'] as $enabled) {
    putenv('BRIDGE_OAUTH_REFRESH_ENABLED=' . $enabled);
    $code = bridge_oauth_issue_code($db, $client, $redirect, $challenge, $subject);
    $access = bridge_oauth_exchange($db, $code, $client, $redirect, $verifier);
    refresh_check(is_array($access) && !isset($access['refresh_token']), 'Legacy grant changed');
    refresh_check(bridge_oauth_introspect($db, $access['access_token']) !== null, 'Legacy token rejected');
    refresh_check(bridge_oauth_exchange($db, $code, $client, $redirect, $verifier) === null, 'Authorization code reused');
}
$issue = function() use ($db, $client, $subject, $redirect, $challenge, $verifier): array {
    $code = bridge_oauth_issue_code($db, $client, $redirect, $challenge, $subject, 'offline_access');
    $first = bridge_oauth_exchange($db, $code, $client, $redirect, $verifier);
    refresh_check(is_array($first), 'Offline authorization failed');
    refresh_test_token($first);
    return $first;
};
$first = $issue();
refresh_check(bridge_oauth_introspect($db, $first['refresh_token']) === null, 'Refresh token accepted as bearer');
refresh_check(bridge_oauth_refresh_rotate($db, $first['refresh_token'], 'wrong-client') === null, 'Wrong client accepted');
refresh_check(bridge_oauth_refresh_rotate($db, 'invalid', $client) === null, 'Malformed token accepted');
$next = bridge_oauth_refresh_rotate($db, $first['refresh_token'], $client);
refresh_check(is_array($next), 'Refresh grant failed');
refresh_test_token($next);
refresh_check($next['refresh_token'] !== $first['refresh_token'], 'Refresh token not rotated');
refresh_check(bridge_oauth_introspect($db, $next['access_token']) !== null, 'Replacement access token rejected');
refresh_check(bridge_oauth_refresh_rotate($db, $first['refresh_token'], $client) === null, 'Used token accepted');
refresh_check(bridge_oauth_refresh_rotate($db, $next['refresh_token'], $client) === null, 'Replay did not revoke rotation family');
refresh_check(bridge_oauth_introspect($db, $next['access_token']) === null, 'Replay did not revoke associated access token');
$another = $issue();
$db->exec('UPDATE oauth_refresh_families SET expires_at = 0');
refresh_check(bridge_oauth_refresh_rotate($db, $another['refresh_token'], $client) === null, 'Expired family refreshed');
$disabled = $issue();
putenv('BRIDGE_OAUTH_REFRESH_ENABLED=0');
refresh_check(bridge_oauth_refresh_rotate($db, $disabled['refresh_token'], $client) === null, 'Disabled flag still allows refreshing');
refresh_check(bridge_oauth_introspect($db, $disabled['access_token']) !== null, 'Existing access token broken by disabling refresh');
echo "PASS: legacy auth, offline consent, token rotation, wrong client, expiry, replay-family revocation and disabling renewal\n";
