<?php
declare(strict_types=1);
header('Content-Type: application/json; charset=utf-8');
header('Cache-Control: no-store');
$issuer = getenv('BRIDGE_OAUTH_ISSUER');
if (!$issuer || !filter_var($issuer, FILTER_VALIDATE_URL) || parse_url($issuer, PHP_URL_SCHEME) !== 'https' || parse_url($issuer, PHP_URL_QUERY) !== null || parse_url($issuer, PHP_URL_FRAGMENT) !== null) {
    http_response_code(503);
    echo json_encode(['error' => 'server_configuration_unavailable']);
    exit;
}
$issuer = rtrim($issuer, '/');
echo json_encode(['resource'=>$issuer.'/mcp', 'authorization_servers'=>[$issuer]], JSON_UNESCAPED_SLASHES);
