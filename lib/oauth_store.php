<?php
declare(strict_types=1);
require_once __DIR__ . '/oauth_pkce.php';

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

function bridge_oauth_issue_code(PDO $db, string $client, string $redirect, string $challenge, string $subject): string {
    if (!bridge_oauth_validate_redirect($redirect) || !preg_match('/^[A-Za-z0-9_-]{43}$/D', $challenge)) {
        throw new InvalidArgumentException('Invalid authorization request');
    }
    $code = bridge_oauth_random_token();
    $stmt = $db->prepare('INSERT INTO oauth_codes (code_hash, client_id, redirect_uri, challenge, subject, expires_at) VALUES (?, ?, ?, ?, ?, ?)');
    $stmt->execute([hash('sha256', $code), $client, $redirect, $challenge, $subject, time() + 300]);
    return $code;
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
        $stmt = $db->prepare('DELETE FROM oauth_codes WHERE code_hash = ?');
        $stmt->execute([$codeHash]);
        $token = bridge_oauth_random_token();
        $stmt = $db->prepare('INSERT INTO oauth_tokens (token_hash, client_id, subject, expires_at) VALUES (?, ?, ?, ?)');
        $stmt->execute([hash('sha256', $token), $client, $row['subject'], time() + 3600]);
        $db->commit();
        return ['access_token' => $token, 'token_type' => 'Bearer', 'expires_in' => 3600];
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
