<?php
declare(strict_types=1);
/** OAuth protected resource metadata. No credentials or private endpoints exposed. */
header('Content-Type: application/json; charset=utf-8');
header('Cache-Control: no-store');
header('X-Content-Type-Options: nosniff');
$resource = getenv('BRIDGE_OAUTH_RESOURCE_URL') ?: '';
$issuer = getenv('BRIDGE_OAUTH_ISSUER_URL') ?: '';
if (!filter_var($resource, FILTER_VALIDATE_URL) || !str_starts_with($resource, 'https://')
    || !filter_var($issuer, FILTER_VALIDATE_URL) || !str_starts_with($issuer, 'https://')) {
    http_response_code(503);
    echo json_encode(['error'=>'OAuth discovery is not configured']);
    exit;
}
echo json_encode([
    'resource'=>$resource,
    'authorization_servers'=>[$issuer],
    'bearer_methods_supported'=>['header'],
    'scopes_supported'=>['bridge:projects']
], JSON_UNESCAPED_SLASHES);
