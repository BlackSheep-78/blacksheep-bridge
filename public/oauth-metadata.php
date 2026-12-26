<?php
declare(strict_types=1);
header('Content-Type: application/json; charset=utf-8');
header('Cache-Control: no-store');
$issuer = getenv('BRIDGE_OAUTH_ISSUER');
if (!$issuer || !filter_var($issuer, FILTER_VALIDATE_URL) || parse_url($issuer, PHP_URL_SCHEME) !== 'https' || parse_url($issuer, PHP_URL_QUERY) !== null || parse_url($issuer, PHP_URL_FRAGMENT) !== null) {
    http_response_code(503);
    echo json_encode(['error'=>'server_configuration_unavailable']);
    exit;
}
$issuer = rtrim($issuer, '/');
$metadata = [
    'issuer'=>$issuer,
    'authorization_endpoint'=>$issuer.'/oauth/authorize',
    'token_endpoint'=>$issuer.'/oauth/token',
    'response_types_supported'=>['code'],
    'grant_types_supported'=>['authorization_code'],
    'code_challenge_methods_supported'=>['S256'],
    'token_endpoint_auth_methods_supported'=>['none'],
];
if (getenv('BRIDGE_OAUTH_REFRESH_ENABLED') === '1') {
    $metadata['grant_types_supported'][] = 'refresh_token';
    $metadata['scopes_supported'] = ['offline_access'];
}
echo json_encode($metadata, JSON_UNESCAPED_SLASHES);
