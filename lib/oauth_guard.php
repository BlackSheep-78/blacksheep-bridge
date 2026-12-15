<?php
declare(strict_types=1);
require_once __DIR__ . '/oauth_store.php';
/** Call before any private MCP operation. Never trust identity from client input. */
function bridge_require_oauth(): array {
    header('Cache-Control: no-store');
    $header = $_SERVER['HTTP_AUTHORIZATION'] ?? '';
    if (!preg_match('/^Bearer ([A-Za-z0-9_-]{20,256})$/D', $header, $m)) {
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
    if (!$identity) bridge_oauth_deny();
    $allowedClient = getenv('BRIDGE_OAUTH_CLIENT_ID');
    if (!$allowedClient || !hash_equals($allowedClient, (string)$identity['client_id'])) bridge_oauth_deny();
    return $identity;
}
function bridge_oauth_deny(): never {
    http_response_code(401);
    header('WWW-Authenticate: Bearer error="invalid_token"');
    header('Content-Type: application/json');
    echo json_encode(['error' => 'invalid_token']);
    exit;
}
