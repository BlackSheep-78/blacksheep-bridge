<?php
declare(strict_types=1);
// Run with dedicated disposable DEV tables only. Never uses the server database.
require_once (getenv('BRIDGE_TEST_SOURCE_ROOT') ?: dirname(__DIR__, 2)) . '/lib/oauth_store.php';
if (getenv('BRIDGE_TEST_ENVIRONMENT') !== 'dev' || getenv('BRIDGE_TEST_DISPOSABLE_DB') !== 'yes') {
    fwrite(STDERR, "Set BRIDGE_TEST_ENVIRONMENT=dev and BRIDGE_TEST_DISPOSABLE_DB=yes\n");
    exit(2);
}
$name = getenv('BRIDGE_OAUTH_DB_NAME') ?: '';
if (!preg_match('/^bridge_test_[A-Za-z0-9_]+$/D', $name)) {
    fwrite(STDERR, "Use a dedicated bridge_test_* database\n");
    exit(2);
}
$db = bridge_oauth_db();
// Temporary tables are private to this connection and disappear on disconnect.
$db->exec('CREATE TEMPORARY TABLE oauth_codes (code_hash CHAR(64) PRIMARY KEY, client_id VARCHAR(255), redirect_uri TEXT, challenge CHAR(43), subject VARCHAR(255), expires_at BIGINT) ENGINE=InnoDB');
$db->exec('CREATE TEMPORARY TABLE oauth_tokens (token_hash CHAR(64) PRIMARY KEY, client_id VARCHAR(255), subject VARCHAR(255), expires_at BIGINT) ENGINE=InnoDB');
function check(bool $ok, string $label): void {
    if (!$ok) throw new RuntimeException('FAIL: ' . $label);
    echo 'PASS: ' . $label . PHP_EOL;
}
$redirect = 'https://example.invalid/callback';
putenv('BRIDGE_OAUTH_REDIRECT_URIS=' . $redirect);
$verifier = str_repeat('a', 43);
$challenge = rtrim(strtr(base64_encode(hash('sha256', $verifier, true)), '+/', '-_'), '=');
check(bridge_oauth_pkce_verify($verifier, $challenge), 'valid PKCE');
check(!bridge_oauth_pkce_verify(str_repeat('b', 43), $challenge), 'wrong PKCE rejected');
check(!bridge_oauth_validate_redirect('https://example.invalid/other'), 'unregistered redirect rejected');
$code = bridge_oauth_issue_code($db, 'test-client', $redirect, $challenge, 'test-subject');
check(bridge_oauth_exchange($db, $code, 'wrong-client', $redirect, $verifier) === null, 'wrong client rejected');
check(bridge_oauth_exchange($db, $code, 'test-client', $redirect, str_repeat('b', 43)) === null, 'wrong verifier rejected');
$token = bridge_oauth_exchange($db, $code, 'test-client', $redirect, $verifier);
check(is_array($token) && $token['token_type'] === 'Bearer', 'code exchanged');
check(bridge_oauth_exchange($db, $code, 'test-client', $redirect, $verifier) === null, 'code replay rejected');
check(bridge_oauth_introspect($db, $token['access_token'])['subject'] === 'test-subject', 'token identity retrieved');
check(bridge_oauth_introspect($db, 'unknown-token') === null, 'unknown token rejected');
$db->exec('UPDATE oauth_tokens SET expires_at = 0');
check(bridge_oauth_introspect($db, $token['access_token']) === null, 'expired token rejected');
$code = bridge_oauth_issue_code($db, 'test-client', $redirect, $challenge, 'test-subject');
$db->exec('UPDATE oauth_codes SET expires_at = 0');
check(bridge_oauth_exchange($db, $code, 'test-client', $redirect, $verifier) === null, 'expired code rejected');
