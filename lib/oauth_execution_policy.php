<?php
declare(strict_types=1);
/** DEV-only additional OAuth execution gate. Never substitutes for OAuth or worker permissions. */
function bridge_oauth_execution_allowed(array $instance, string $action, ?array $identity): bool {
    if (($instance['environment'] ?? null) !== 'dev') return false;
    if (!is_array($identity) || !is_string($identity['subject'] ?? null) || $identity['subject'] === '') return false;
    if (!is_string($identity['client_id'] ?? null) || $identity['client_id'] === '') return false;
    $client = getenv('BRIDGE_OAUTH_CLIENT_ID');
    if (!is_string($client) || $client === '' || !hash_equals($client, $identity['client_id'])) return false;
    if (!is_int($identity['expires_at'] ?? null) || $identity['expires_at'] <= time()) return false;
    if (!in_array($action, $instance['permissions'] ?? [], true)) return false;
    return in_array($action, ['diff', 'git_status', 'git_history', 'commit', 'push', 'scan', 'search', 'mkdir', 'pull', 'install', 'clone_repository', 'create_repository'], true);
}
