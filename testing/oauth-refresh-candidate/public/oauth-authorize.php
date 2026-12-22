<?php
declare(strict_types=1);
/**
 * Development-only Bridge OAuth authorization endpoint.
 * Google OIDC authenticates the user; Bridge issues its own one-time PKCE code.
 * Requires HTTPS, PHP sessions, curl, and env configuration documented below.
 */
require_once dirname(__DIR__) . '/lib/oauth_store.php';
header('Cache-Control: no-store');
header('X-Content-Type-Options: nosniff');
function fail_auth(int $status, string $message): never {
    http_response_code($status);
    header('Content-Type: text/plain; charset=utf-8');
    echo $message;
    exit;
}
function required_env(string $name): string {
    $value = getenv($name);
    if (!$value) throw new RuntimeException("Missing configuration: $name");
    return $value;
}
function oauth_post(string $url, array $params): array {
    $ch = curl_init($url);
    curl_setopt_array($ch, [
        CURLOPT_POST => true, CURLOPT_POSTFIELDS => http_build_query($params),
        CURLOPT_RETURNTRANSFER => true, CURLOPT_TIMEOUT => 12,
        CURLOPT_HTTPHEADER => ['Content-Type: application/x-www-form-urlencoded'],
    ]);
    $body = curl_exec($ch);
    $status = curl_getinfo($ch, CURLINFO_HTTP_CODE);
    curl_close($ch);
    if (!is_string($body) || $status !== 200) throw new RuntimeException('Google token request failed');
    $data = json_decode($body, true);
    if (!is_array($data)) throw new RuntimeException('Invalid Google token response');
    return $data;
}
function google_identity(string $accessToken): array {
    $ch = curl_init('https://openidconnect.googleapis.com/v1/userinfo');
    curl_setopt_array($ch, [
        CURLOPT_RETURNTRANSFER => true, CURLOPT_TIMEOUT => 12,
        CURLOPT_HTTPHEADER => ['Authorization: Bearer ' . $accessToken],
    ]);
    $body = curl_exec($ch);
    $status = curl_getinfo($ch, CURLINFO_HTTP_CODE);
    curl_close($ch);
    if (!is_string($body) || $status !== 200) throw new RuntimeException('Google identity request failed');
    $data = json_decode($body, true);
    if (!is_array($data) || empty($data['sub']) || ($data['email_verified'] ?? false) !== true) {
        throw new RuntimeException('Google identity not verified');
    }
    return $data;
}
try {
    if (($_SERVER['HTTPS'] ?? '') !== 'on') {
        fail_auth(400, 'HTTPS required');
    }
    $googleClient = required_env('BRIDGE_GOOGLE_CLIENT_ID');
    $googleSecret = required_env('BRIDGE_GOOGLE_CLIENT_SECRET');
    $callback = required_env('BRIDGE_GOOGLE_CALLBACK_URL');
    // The callback must point to this same authorization handler.
    // Never use an untrusted Host header to construct this URL.
    $allowedClient = required_env('BRIDGE_OAUTH_CLIENT_ID');
    $allowedEmail = strtolower(required_env('BRIDGE_OAUTH_ALLOWED_EMAIL'));
    if (!filter_var($callback, FILTER_VALIDATE_URL) || parse_url($callback, PHP_URL_SCHEME) !== 'https' || parse_url($callback, PHP_URL_QUERY) !== null || parse_url($callback, PHP_URL_FRAGMENT) !== null) {
        throw new RuntimeException('Invalid Google callback URL');
    }
    session_name('bridge_oauth');
    session_set_cookie_params(['secure' => true, 'httponly' => true, 'samesite' => 'Lax', 'path' => '/']);
    session_start();
    if (($_SERVER['REQUEST_METHOD'] ?? '') === 'GET' && isset($_GET['code'], $_GET['state'])) {
        $pending = $_SESSION['google_pending'] ?? null;
        unset($_SESSION['google_pending']);
        if (!is_array($pending) || !is_string($_GET['state']) ||
            !hash_equals($pending['google_state'], $_GET['state']) ||
            ($pending['created'] + 600 < time())) fail_auth(400, 'Invalid or expired login state');
        $tokens = oauth_post('https://oauth2.googleapis.com/token', [
            'grant_type' => 'authorization_code', 'code' => $_GET['code'],
            'client_id' => $googleClient, 'client_secret' => $googleSecret,
            'redirect_uri' => $callback,
        ]);
        if (empty($tokens['access_token'])) throw new RuntimeException('Missing Google access token');
        $identity = google_identity($tokens['access_token']);
        // DEV diagnostic: compare the actual values used for authorization.
        // Never expose these addresses in the HTTP response or public web logs.
        $googleEmailRaw = (string)($identity['email'] ?? '');
        $apacheEmailRaw = $allowedEmail;
        $actualEmail = strtolower(trim($googleEmailRaw));
        $expectedEmail = strtolower(trim($apacheEmailRaw));
        $emailsMatch = hash_equals($expectedEmail, $actualEmail);
        $diagnosticEnabled = getenv('BRIDGE_OAUTH_EMAIL_DIAGNOSTIC') === '1';
        if ($diagnosticEnabled) {
            $logPath = '/var/log/blacksheep-bridge/oauth-email-comparison.log';
            $line = gmdate('c') . ' google_email=' . json_encode($googleEmailRaw)
                . ' apache_email=' . json_encode($apacheEmailRaw)
                . ' normalized_google=' . json_encode($actualEmail)
                . ' normalized_apache=' . json_encode($expectedEmail)
                . ' comparison=' . ($emailsMatch ? 'EQUAL' : 'NOT_EQUAL') . PHP_EOL;
            // Only write to a pre-created, private, Apache-writable log.
            if (is_file($logPath) && is_writable($logPath)) {
                file_put_contents($logPath, $line, FILE_APPEND | LOCK_EX);
            } else {
                error_log('bridge_oauth_email_diagnostic_unavailable');
            }
        }
        if (!$emailsMatch) {
            $actualParts = explode('@', $actualEmail, 2);
            $expectedParts = explode('@', $expectedEmail, 2);
            $domainMatch = count($actualParts) === 2 && count($expectedParts) === 2
                && hash_equals($expectedParts[1], $actualParts[1]);
            $localMatch = count($actualParts) === 2 && count($expectedParts) === 2
                && hash_equals($expectedParts[0], $actualParts[0]);
            error_log('bridge_oauth_denied reason=account_mismatch domain_match='
                . ($domainMatch ? 'yes' : 'no') . ' localpart_match='
                . ($localMatch ? 'yes' : 'no'));
            fail_auth(403, 'Account not authorized');
        }
        $_SESSION['bridge_consent'] = [
            'client' => $pending['client'], 'redirect' => $pending['redirect'],
            'challenge' => $pending['challenge'], 'state' => $pending['state'],
            'subject' => $identity['sub'], 'csrf' => bin2hex(random_bytes(24)),
            'created' => time(),
        ];
        if (bridge_oauth_refresh_enabled() && ($pending['scope'] ?? '') === BRIDGE_OAUTH_REFRESH_SCOPE) {
            $_SESSION['bridge_consent']['scope'] = BRIDGE_OAUTH_REFRESH_SCOPE;
        }
        header('Location: ' . $callback . '?consent=1', true, 303);
        exit;
    }
    if (($_SERVER['REQUEST_METHOD'] ?? '') === 'POST' && ($_POST['action'] ?? '') === 'approve') {
        $pending = $_SESSION['bridge_consent'] ?? null;
        unset($_SESSION['bridge_consent']);
        if (!is_array($pending) || !isset($_POST['csrf']) || !is_string($_POST['csrf']) ||
            !hash_equals($pending['csrf'], $_POST['csrf']) || $pending['created'] + 600 < time()) {
            fail_auth(400, 'Invalid consent');
        }
        if (parse_url($pending['redirect'], PHP_URL_FRAGMENT) !== null) fail_auth(400, 'Invalid redirect');
        $scope = bridge_oauth_refresh_enabled() ? ($pending['scope'] ?? '') : '';
        $code = bridge_oauth_issue_code(bridge_oauth_db(), $pending['client'],
            $pending['redirect'], $pending['challenge'], $pending['subject'], $scope);
        $separator = str_contains($pending['redirect'], '?') ? '&' : '?';
        header('Location: ' . $pending['redirect'] . $separator .
            http_build_query(['code' => $code, 'state' => $pending['state']]), true, 303);
        exit;
    }
    if (($_SERVER['REQUEST_METHOD'] ?? '') === 'GET' && isset($_GET['consent'])) {
        $pending = $_SESSION['bridge_consent'] ?? null;
        if (!is_array($pending) || $pending['created'] + 600 < time()) fail_auth(400, 'Consent expired');
        header('Content-Type: text/html; charset=utf-8');
        $csrf = htmlspecialchars($pending['csrf'], ENT_QUOTES, 'UTF-8');
        $offlineNotice = bridge_oauth_refresh_enabled() && ($pending['scope'] ?? '') === BRIDGE_OAUTH_REFRESH_SCOPE
            ? '<p>Allow ChatGPT to renew this Bridge connection automatically for up to 30 days, without asking you to sign in again each hour?</p>'
            : '';
        echo '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Authorize Black Sheep Bridge</title>'
            .'<style>*{box-sizing:border-box}body{margin:0;min-height:100vh;min-height:100dvh;display:grid;place-items:center;padding:24px;background:#f4f6f9;color:#17212f;font:16px/1.5 system-ui,-apple-system,Segoe UI,sans-serif}.panel{width:100%;max-width:440px;background:#fff;border:1px solid #dbe1e8;border-radius:18px;padding:clamp(24px,6vw,40px);box-shadow:0 12px 40px #17212f12}h1{font-size:clamp(24px,6vw,30px);line-height:1.2;margin:0 0 18px}p{margin:0 0 28px;color:#475569}button{display:block;width:100%;min-height:54px;border:0;border-radius:12px;background:#174ea6;color:#fff;font:600 17px system-ui,sans-serif;cursor:pointer}button:focus-visible{outline:3px solid #f59e0b;outline-offset:3px}button:hover{background:#123d83}@media(max-width:360px){body{padding:12px}.panel{padding:24px 20px}}</style></head><body><main class="panel"><h1>Authorize Black Sheep Bridge</h1><p>Allow the configured ChatGPT client to access Bridge tools as your account?</p>'
            .$offlineNotice
            .'<form method="post"><input type="hidden" name="action" value="approve">'
            .'<input type="hidden" name="csrf" value="'.$csrf.'"><button type="submit">Allow access</button></form></main></body></html>';
        exit;
    }
    if (($_SERVER['REQUEST_METHOD'] ?? '') !== 'GET') fail_auth(405, 'Method not allowed');
    foreach (['response_type', 'client_id', 'redirect_uri', 'code_challenge', 'code_challenge_method', 'state'] as $key) {
        if (!isset($_GET[$key]) || !is_string($_GET[$key])) fail_auth(400, 'Missing OAuth parameter');
    }
    if ($_GET['response_type'] !== 'code' || $_GET['client_id'] !== $allowedClient ||
        $_GET['code_challenge_method'] !== 'S256' ||
        !bridge_oauth_validate_redirect($_GET['redirect_uri']) ||
        !preg_match('/^[A-Za-z0-9_-]{43}$/D', $_GET['code_challenge']) ||
        strlen($_GET['state']) < 8 || strlen($_GET['state']) > 512) fail_auth(400, 'Invalid OAuth request');
    $scope = '';
    if (bridge_oauth_refresh_enabled()) {
        $scope = bridge_oauth_refresh_scope($_GET['scope'] ?? null);
        if ($scope === null) fail_auth(400, 'Unsupported OAuth scope');
    }
    $googleState = bridge_oauth_random_token();
    $_SESSION['google_pending'] = [
        'google_state' => $googleState, 'created' => time(),
        'client' => $_GET['client_id'], 'redirect' => $_GET['redirect_uri'],
        'challenge' => $_GET['code_challenge'], 'state' => $_GET['state'],
    ];
    if ($scope === BRIDGE_OAUTH_REFRESH_SCOPE) {
        $_SESSION['google_pending']['scope'] = $scope;
    }
    session_write_close();
    header('Location: https://accounts.google.com/o/oauth2/v2/auth?' . http_build_query([
        'response_type' => 'code', 'client_id' => $googleClient,
        'redirect_uri' => $callback, 'scope' => 'openid email',
        'state' => $googleState, 'prompt' => 'select_account',
    ]), true, 302);
} catch (Throwable $e) {
    error_log('Bridge authorization failed: ' . get_class($e));
    fail_auth(503, 'Authorization temporarily unavailable');
}
