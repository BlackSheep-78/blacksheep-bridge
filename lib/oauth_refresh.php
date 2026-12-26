<?php
declare(strict_types=1);
require_once __DIR__ . '/oauth_pkce.php';

const BRIDGE_OAUTH_REFRESH_TTL_SECONDS = 30 * 24 * 60 * 60;
const BRIDGE_OAUTH_REFRESH_SCOPE = 'offline_access';

/** Opt-in: old deployments and tokens need no new SQL tables unless enabled. */
function bridge_oauth_refresh_enabled(): bool {
    return getenv('BRIDGE_OAUTH_REFRESH_ENABLED') === '1';
}

/** Return canonical supported scope, empty for an omitted request, null for invalid. */
function bridge_oauth_refresh_scope(mixed $scope): ?string {
    if ($scope === null || $scope === '') return '';
    if ($scope === BRIDGE_OAUTH_REFRESH_SCOPE) return BRIDGE_OAUTH_REFRESH_SCOPE;
    return null;
}

function bridge_oauth_refresh_random_token(): string {
    return 'rt_' . bridge_oauth_random_token();
}

/** The family and its first access/refresh tokens are created within code redemption. */
function bridge_oauth_refresh_new_family(PDO $db, string $client, string $subject, string $accessHash): array {
    if (!bridge_oauth_refresh_enabled() || !$db->inTransaction()) {
        throw new LogicException('Refresh issuance requires an enabled transactional exchange');
    }
    $family = bin2hex(random_bytes(32));
    $refresh = bridge_oauth_refresh_random_token();
    $stmt = $db->prepare('INSERT INTO oauth_refresh_families (family_id, client_id, subject, expires_at, revoked_at) VALUES (?, ?, ?, ?, NULL)');
    $stmt->execute([$family, $client, $subject, time() + BRIDGE_OAUTH_REFRESH_TTL_SECONDS]);
    $stmt = $db->prepare('INSERT INTO oauth_refresh_tokens (token_hash, family_id, used_at) VALUES (?, ?, NULL)');
    $stmt->execute([hash('sha256', $refresh), $family]);
    $stmt = $db->prepare('INSERT INTO oauth_refresh_access (token_hash, family_id) VALUES (?, ?)');
    $stmt->execute([$accessHash, $family]);
    return ['refresh_token' => $refresh, 'scope' => BRIDGE_OAUTH_REFRESH_SCOPE];
}

/**
 * Redeem a refresh token exactly once, rotating it and issuing a fresh bearer.
 * Lock the family before locking its token to serialize concurrent redemptions
 * of any generation. A replay atomically revokes the family and every linked bearer,
 * without affecting legacy or unrelated sessions.
 */
function bridge_oauth_refresh_rotate(PDO $db, string $token, string $client): ?array {
    if (!bridge_oauth_refresh_enabled() || !preg_match('/^rt_[A-Za-z0-9_-]{43}$/D', $token)) {
        return null;
    }
    $tokenHash = hash('sha256', $token);
    $db->beginTransaction();
    try {
        $stmt = $db->prepare('SELECT family_id FROM oauth_refresh_tokens WHERE token_hash = ?');
        $stmt->execute([$tokenHash]);
        $lookup = $stmt->fetch();
        if (!$lookup) {
            $db->rollBack();
            return null;
        }
        $family = $lookup['family_id'];
        // The locking reads below see the current committed state even under repeatable read.
        $stmt = $db->prepare('SELECT client_id, subject, expires_at, revoked_at FROM oauth_refresh_families WHERE family_id = ? FOR UPDATE');
        $stmt->execute([$family]);
        $session = $stmt->fetch();
        $now = time();
        if (!$session || !hash_equals($session['client_id'], $client) ||
            $session['revoked_at'] !== null || (int)$session['expires_at'] <= $now) {
            $db->rollBack();
            return null;
        }
        $stmt = $db->prepare('SELECT used_at FROM oauth_refresh_tokens WHERE token_hash = ? AND family_id = ? FOR UPDATE');
        $stmt->execute([$tokenHash, $family]);
        $current = $stmt->fetch();
        if (!$current) {
            $db->rollBack();
            return null;
        }
        if ($current['used_at'] !== null) {
            $stmt = $db->prepare('UPDATE oauth_refresh_families SET revoked_at = ? WHERE family_id = ?');
            $stmt->execute([$now, $family]);
            $stmt = $db->prepare('DELETE FROM oauth_tokens WHERE token_hash IN (SELECT token_hash FROM oauth_refresh_access WHERE family_id = ?)');
            $stmt->execute([$family]);
            $db->commit();
            return null;
        }
        $stmt = $db->prepare('UPDATE oauth_refresh_tokens SET used_at = ? WHERE token_hash = ? AND family_id = ? AND used_at IS NULL');
        $stmt->execute([$now, $tokenHash, $family]);
        if ($stmt->rowCount() !== 1) throw new RuntimeException('Refresh token rotation was not exclusive');
        $refresh = bridge_oauth_refresh_random_token();
        $stmt = $db->prepare('INSERT INTO oauth_refresh_tokens (token_hash, family_id, used_at) VALUES (?, ?, NULL)');
        $stmt->execute([hash('sha256', $refresh), $family]);
        $access = bridge_oauth_random_token();
        $accessHash = hash('sha256', $access);
        $stmt = $db->prepare('INSERT INTO oauth_tokens (token_hash, client_id, subject, expires_at) VALUES (?, ?, ?, ?)');
        $stmt->execute([$accessHash, $client, $session['subject'], $now + 3600]);
        $stmt = $db->prepare('INSERT INTO oauth_refresh_access (token_hash, family_id) VALUES (?, ?)');
        $stmt->execute([$accessHash, $family]);
        $db->commit();
        return ['access_token' => $access, 'token_type' => 'Bearer', 'expires_in' => 3600,
            'refresh_token' => $refresh, 'scope' => BRIDGE_OAUTH_REFRESH_SCOPE];
    } catch (Throwable $e) {
        if ($db->inTransaction()) $db->rollBack();
        throw $e;
    }
}
