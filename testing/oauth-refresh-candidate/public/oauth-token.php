<?php
declare(strict_types=1);
/** OAuth 2.0 token exchange; public PKCE clients and opt-in refresh. */
require_once dirname(__DIR__) . '/lib/oauth_store.php';
header('Content-Type: application/json; charset=utf-8');
header('Cache-Control: no-store');
header('Pragma: no-cache');
header('X-Content-Type-Options: nosniff');
function token_error(string $error, int $status = 400): never {
    http_response_code($status);
    echo json_encode(['error' => $error], JSON_UNESCAPED_SLASHES);
    exit;
}
if (($_SERVER['REQUEST_METHOD'] ?? '') !== 'POST') {
    header('Allow: POST');
    token_error('invalid_request', 405);
}
if (stripos($_SERVER['CONTENT_TYPE'] ?? '', 'application/x-www-form-urlencoded') !== 0) {
    token_error('invalid_request', 415);
}
if ((int)($_SERVER['CONTENT_LENGTH'] ?? 0) > 8192) token_error('invalid_request', 413);
$raw = file_get_contents('php://input', false, null, 0, 8193);
if ($raw === false || strlen($raw) > 8192) token_error('invalid_request', 413);
parse_str($raw, $input);
if (bridge_oauth_refresh_enabled() && ($input['grant_type'] ?? null) === 'refresh_token') {
    foreach (['refresh_token','client_id'] as $field) {
        if (!isset($input[$field]) || !is_string($input[$field]) || $input[$field] === '') token_error('invalid_request');
    }
    if (isset($input['client_secret'])) token_error('invalid_client', 401);
    $registeredClient = getenv('BRIDGE_OAUTH_CLIENT_ID');
    if (!$registeredClient || !hash_equals($registeredClient, $input['client_id'])) token_error('invalid_client', 401);
    // Refresh cannot change the approved scope.
    if (array_key_exists('scope', $input) && $input['scope'] !== BRIDGE_OAUTH_REFRESH_SCOPE) token_error('invalid_scope');
    try {
        $token = bridge_oauth_refresh_rotate(bridge_oauth_db(), $input['refresh_token'], $input['client_id']);
    } catch (Throwable $e) {
        error_log('OAuth refresh exchange unavailable: ' . get_class($e));
        token_error('server_error', 503);
    }
    if ($token === null) token_error('invalid_grant');
    echo json_encode($token, JSON_UNESCAPED_SLASHES);
    exit;
}
foreach (['grant_type','code','client_id','redirect_uri','code_verifier'] as $field) {
    if (!isset($input[$field]) || !is_string($input[$field]) || $input[$field] === '') token_error('invalid_request');
}
if ($input['grant_type'] !== 'authorization_code') token_error('unsupported_grant_type');
if (isset($input['client_secret'])) token_error('invalid_client', 401);
$registeredClient = getenv('BRIDGE_OAUTH_CLIENT_ID');
if (!$registeredClient || !hash_equals($registeredClient, $input['client_id'])) token_error('invalid_client', 401);
if (!bridge_oauth_validate_redirect($input['redirect_uri'])) token_error('invalid_request');
try {
    $db = bridge_oauth_db();
    $token = bridge_oauth_exchange($db, $input['code'], $input['client_id'], $input['redirect_uri'], $input['code_verifier']);
} catch (Throwable $e) {
    error_log('OAuth token exchange unavailable: ' . get_class($e));
    token_error('server_error', 503);
}
if ($token === null) token_error('invalid_grant');
echo json_encode($token, JSON_UNESCAPED_SLASHES);
