<?php
declare(strict_types=1);
require_once __DIR__ . '/oauth_pkce.php';
require_once __DIR__ . '/oauth_refresh.php';

/** Dedicated MySQL database and least-privilege credentials, configured outside Git. */
function bridge_oauth_db(): PDO {
    $host = getenv('BRIDGE_OAUTH_DB_HOST') ?: '127.0.0.1';
    $port = getenv('BRIDGE_OAUTH_DB_PORT') ?: '3306';
    $name = getenv('BRIDGE_OAUTH_DB_NAME');
    $user = getenv('BRIDGE_OAUTH_DB_USER');
    $pass = getenv('BRIDGE_OAUTH_DB_PASSWORD');
    if (!$name || !$user || $pass === false || !ctype_digit($port)) {
        throw new RuntimeException('Missing OAuth MySQL configuration');
    }
    if (!preg_match('/^[A-Za-z0-9_]+$/D', $name)) {
        throw new RuntimeException('Invalid database name');
    }
    return new PDO(
        "mysql:host={$host};port={$port};dbname={$name};charset=utf8mb4",
        $user, $pass,
        [PDO::ATTR_ERRMODE => PDO::ERRMODE_EXCEPTION,
         PDO::ATTR_EMULATE_PREPARES => false,
         PDO::ATTR_DEFAULT_FETCH_MODE => PDO::FETCH_ASSOC]
    );
}

function bridge_oauth_issue_code(PDO $db, string $client, string $redirect, string $challenge, string $subject, string $scope = ''): string {
    if (!bridge_oauth_validate_redirect($redirect) || !preg_match('/^[A-Za-z0-9_-]{43}$/D', $challenge)) {
        throw new InvalidArgumentException('Invalid authorization request');
    }
    $code = bridge_oauth_random_token();
    $codeHash = hash('sha256', $code);
    $persistScope = bridge_oauth_refresh_enabled() && $scope !== '';
    if ($persistScope && $scope !== BRIDGE_OAUTH_REFRESH_SCOPE) {
        throw new InvalidArgumentException('Unsupported authorization scope');
    }
    // With refresh disabled or unrequested, retain the original one-row code issuance.
    if ($persistScope) $db->beginTransaction();
    try {
        $stmt = $db->prepare('INSERT INTO oauth_codes (code_hash, client_id, redirect_uri, challenge, subject, expires_at) VALUES (?, ?, ?, ?, ?, ?)');
        $stmt->execute([$codeHash, $client, $redirect, $challenge, $subject, time() + 300]);
        if ($persistScope) {
            $stmt = $db->prepare('INSERT INTO oauth_code_scopes (code_hash, scope) VALUES (?, ?)');
            $stmt->execute([$codeHash, $scope]);
            $db->commit();
        }
        return $code;
    } catch (Throwable $e) {
        if ($persistScope && $db->inTransaction()) $db->rollBack();
        throw $e;
    }
}

function bridge_oauth_exchange(PDO $db, string $code, string $client, string $redirect, string $verifier): ?array {
    if (!bridge_oauth_validate_redirect($redirect)) return null;
    $db->beginTransaction();
    try {
        // Row locking prevents two simultaneous requests from redeeming the same code.
        $stmt = $db->prepare('SELECT client_id, redirect_uri, challenge, subject, expires_at FROM oauth_codes WHERE code_hash = ? FOR UPDATE');
        $codeHash = hash('sha256', $code);
        $stmt->execute([$codeHash]);
        $row = $stmt->fetch();
        $valid = $row && hash_equals($row['client_id'], $client)
            && hash_equals($row['redirect_uri'], $redirect)
            && (int)$row['expires_at'] >= time()
            && bridge_oauth_pkce_verify($verifier, $row['challenge']);
        if (!$valid) {
            $db->rollBack();
            return null;
        }
        $scope = '';
        if (bridge_oauth_refresh_enabled()) {
            $stmt = $db->prepare('SELECT scope FROM oauth_code_scopes WHERE code_hash = ?');
            $stmt->execute([$codeHash]);
            $scopeRow = $stmt->fetch();
            if ($scopeRow) {
                if ($scopeRow['scope'] !== BRIDGE_OAUTH_REFRESH_SCOPE) {
                    throw new RuntimeException('Invalid recorded authorization scope');
                }
                $scope = $scopeRow['scope'];
                $stmt = $db->prepare('DELETE FROM oauth_code_scopes WHERE code_hash = ?');
                $stmt->execute([$codeHash]);
            }
        }
        $stmt = $db->prepare('DELETE FROM oauth_codes WHERE code_hash = ?');
        $stmt->execute([$codeHash]);
        $token = bridge_oauth_random_token();
        $accessHash = hash('sha256', $token);
        $stmt = $db->prepare('INSERT INTO oauth_tokens (token_hash, client_id, subject, expires_at) VALUES (?, ?, ?, ?)');
        $stmt->execute([$accessHash, $client, $row['subject'], time() + 3600]);
        $response = ['access_token' => $token, 'token_type' => 'Bearer', 'expires_in' => 3600];
        if ($scope === BRIDGE_OAUTH_REFRESH_SCOPE) {
            $response += bridge_oauth_refresh_new_family($db, $client, $row['subject'], $accessHash);
        }
        $db->commit();
        return $response;
    } catch (Throwable $e) {
        if ($db->inTransaction()) $db->rollBack();
        throw $e;
    }
}

function bridge_oauth_introspect(PDO $db, string $token): ?array {
    $stmt = $db->prepare('SELECT client_id, subject, expires_at FROM oauth_tokens WHERE token_hash = ? AND expires_at > ?');
    $stmt->execute([hash('sha256', $token), time()]);
    return $stmt->fetch() ?: null;
}
