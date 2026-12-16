<?php
declare(strict_types=1);
require_once __DIR__ . '/oauth_store.php';
/** Call before any private MCP operation. Never trust identity from client input. */
function bridge_require_oauth(): array {
    header('Cache-Control: no-store');
    $header = (string)($_SERVER['HTTP_AUTHORIZATION'] ?? $_SERVER['REDIRECT_HTTP_AUTHORIZATION'] ?? '');
    if ($header === '' && function_exists('getallheaders')) {
        foreach (getallheaders() as $name => $value) {
            if (strcasecmp($name, 'Authorization') === 0) {
                $header = (string)$value;
                break;
            }
        }
    }
    if (getenv('BRIDGE_OAUTH_EMAIL_DIAGNOSTIC') === '1') {
        error_log('Bridge OAuth guard: authorization_header=' . ($header === '' ? 'missing' : 'present'));
    }
    // DEV-only diagnostic. Never log bearer tokens or full headers.
    $diagnostic = getenv('BRIDGE_OAUTH_EMAIL_DIAGNOSTIC') === '1';
    if ($diagnostic) {
        error_log('Bridge OAuth guard: authorization_header=' . ($header === '' ? 'missing' : 'present'));
    }
    if (!preg_match('/^Bearer ([A-Za-z0-9_-]{20,256})$/D', $header, $m)) {
        if ($diagnostic) error_log('Bridge OAuth guard: bearer_format_invalid');
        if (getenv('BRIDGE_OAUTH_EMAIL_DIAGNOSTIC') === '1') error_log('Bridge OAuth guard: bearer_format_invalid');
        bridge_oauth_deny();
    }
    try {
        $identity = bridge_oauth_introspect(bridge_oauth_db(), $m[1]);
    } catch (Throwable $e) {
        error_log('Bridge OAuth validation error: ' . get_class($e));
        http_response_code(503);
        header('Content-Type: application/json');
        echo json_encode(['error' => 'temporarily_unavailable']);
        exit;
    }
    if (!$identity) {
        if ($diagnostic) error_log('Bridge OAuth guard: token_not_found_or_expired');
        bridge_oauth_deny();
    }
    $allowedClient = getenv('BRIDGE_OAUTH_CLIENT_ID');
    if (!$allowedClient || !hash_equals($allowedClient, (string)$identity['client_id'])) {
        if ($diagnostic) error_log('Bridge OAuth guard: client_id_mismatch');
        bridge_oauth_deny();
    }
    if ($diagnostic) error_log('Bridge OAuth guard: authenticated');
    return $identity;
}
function bridge_oauth_deny(): never {
    http_response_code(401);
    header('WWW-Authenticate: Bearer resource_metadata="https://dev.bridge.blacksheep-node-c04fe.com/.well-known/oauth-protected-resource", error="invalid_token"');
    header('Content-Type: application/json');
    echo json_encode(['error' => 'invalid_token']);
    exit;
}
