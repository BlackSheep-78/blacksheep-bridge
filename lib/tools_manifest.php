<?php
declare(strict_types=1);

/** Only projects is migrated in manifest version 1. No executable paths come from JSON. */
function bridge_manifest_projects(string $root): array {
    try {
        $raw = @file_get_contents($root . '/tools.manifest.json');
        if ($raw === false || strlen($raw) > 65536) throw new RuntimeException();
        $manifest = json_decode($raw, true, 32, JSON_THROW_ON_ERROR);
        if (!is_array($manifest) || ($manifest['manifestVersion'] ?? null) !== 1 ||
            !is_array($manifest['tools'] ?? null) || count($manifest['tools']) !== 1) throw new RuntimeException();
        $tool = $manifest['tools'][0] ?? null;
        if (!is_array($tool) || ($tool['name'] ?? null) !== 'projects' ||
            !is_string($tool['description'] ?? null) || trim($tool['description']) === '') throw new RuntimeException();
        if (array_diff(array_keys($manifest), ['$schema','manifestVersion','tools']) ||
            array_diff(array_keys($tool), ['name','description','inputSchema','annotations','x-bridge'])) throw new RuntimeException();
        $schema = $tool['inputSchema'] ?? null;
        // Supported arguments are deliberately bounded for this first migration.
        if (!is_array($schema) || ($schema['type'] ?? null) !== 'object' ||
            ($schema['additionalProperties'] ?? null) !== false ||
            !is_array($schema['properties'] ?? null) ||
            array_keys($schema['properties']) !== ['environment'] ||
            ($schema['properties']['environment']['type'] ?? null) !== 'string' ||
            array_diff(array_keys($schema), ['type','properties','additionalProperties'])) throw new RuntimeException();
        $settings = $tool['x-bridge'] ?? null;
        if (!is_array($settings) || !is_bool($settings['enabled'] ?? null) ||
            ($settings['handler'] ?? null) !== 'projects' || ($settings['authorization'] ?? null) !== 'owner' ||
            array_diff(array_keys($settings), ['enabled','handler','transports','authorization'])) throw new RuntimeException();
        $transports = $settings['transports'] ?? null;
        if (!is_array($transports) || !array_is_list($transports) || !$transports ||
            count(array_unique($transports, SORT_REGULAR)) !== count($transports)) throw new RuntimeException();
        foreach ($transports as $transport) if (!in_array($transport, ['mcp','rest'], true)) throw new RuntimeException();
        if (isset($tool['annotations']) && !is_array($tool['annotations'])) throw new RuntimeException();
        // JSON object fields must remain objects on the MCP wire, even when empty.
        $tool['inputSchema']['properties'] = (object)$schema['properties'];
        return $tool;
    } catch (Throwable $e) {
        throw new RuntimeException('Tool manifest unavailable', 0, $e);
    }
}

/** Authenticated transport context is supplied by the adapter, never by request arguments. */
function bridge_manifest_execute_projects(string $root, array $args, string $transport, array $instance, ?array $principal): array {
    try { $tool = bridge_manifest_projects($root); }
    catch (RuntimeException $e) { return ['ok'=>false,'error'=>'Tool manifest unavailable','_http'=>503]; }
    $settings = $tool['x-bridge'];
    if (!$settings['enabled'] || !in_array($transport, $settings['transports'], true)) {
        return ['ok'=>false,'error'=>'Tool disabled for this transport','_http'=>403];
    }
    if (!bridge_core_allowed($instance, 'projects')) return ['ok'=>false,'error'=>'Action not authorized','_http'=>403];
    // OAuth currently admits one configured owner account at authorization time.
    // A deployment token is a privileged server credential, not an individual user identity.
    $authorized = $transport === 'mcp'
        ? is_array($principal) && is_string($principal['subject'] ?? null) && $principal['subject'] !== ''
            && is_string($principal['client_id'] ?? null) && ($client = getenv('BRIDGE_OAUTH_CLIENT_ID'))
            && hash_equals($client, $principal['client_id']) && (int)($principal['expires_at'] ?? 0) > time()
        : $transport === 'rest' && ($principal['deployment_token_validated'] ?? false) === true;
    if (!$authorized) return ['ok'=>false,'error'=>'Action not authorized','_http'=>403];
    $properties = (array)$tool['inputSchema']['properties'];
    foreach ($args as $key=>$value) {
        if (!array_key_exists($key, $properties) || !is_string($value)) return ['ok'=>false,'error'=>'Invalid tool arguments','_http'=>400];
    }
    if (isset($args['environment']) && $args['environment'] !== ($instance['environment'] ?? null)) {
        return ['ok'=>false,'error'=>'Environment mismatch','_http'=>400];
    }
    // Fixed handler allowlist: the manifest cannot select arbitrary PHP functions or commands.
    return bridge_core_dispatch($root, ['action'=>'projects'] + $args);
}
