<?php
declare(strict_types=1);
function bridge_oauth_validate_redirect(string $uri): bool {
    $p = parse_url($uri);
    if ($p === false || !isset($p['scheme'], $p['host']) || strtolower($p['scheme']) !== 'https') return false;
    if (isset($p['user']) || isset($p['pass']) || isset($p['fragment'])) return false;
    $allowed = array_filter(array_map('trim', explode(',', getenv('BRIDGE_OAUTH_REDIRECT_URIS') ?: '')));
    return in_array($uri, $allowed, true);
}
function bridge_oauth_pkce_verify(string $verifier, string $challenge): bool {
    if (!preg_match('/^[A-Za-z0-9._~-]{43,128}$/D', $verifier)) return false;
    if (!preg_match('/^[A-Za-z0-9_-]{43}$/D', $challenge)) return false;
    $computed = rtrim(strtr(base64_encode(hash('sha256', $verifier, true)), '+/', '-_'), '=');
    return hash_equals($challenge, $computed);
}
function bridge_oauth_random_token(): string {
    return rtrim(strtr(base64_encode(random_bytes(32)), '+/', '-_'), '=');
}
