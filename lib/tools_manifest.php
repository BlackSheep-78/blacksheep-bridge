<?php
declare(strict_types=1);

/** Fixed allowlist of manifest-managed handlers and their supported arguments.
 *  No executable paths or function names are selected from JSON.
 */
function bridge_manifest_handler_arguments(): array {
    return [
        'projects' => ['environment' => ['type' => 'string']],
        'list' => [
            'project' => ['type' => 'string'],
            'path' => ['type' => 'string'],
            'environment' => ['type' => 'string'],
            'offset' => ['type' => 'integer', 'minimum' => 0],
            'limit' => ['type' => 'integer', 'minimum' => 1, 'maximum' => 500],
        ],
        'read' => [
            'project' => ['type' => 'string'],
            'path' => ['type' => 'string', 'minLength' => 1],
            'environment' => ['type' => 'string'],
        ],
        'write' => [
            'project' => ['type' => 'string'],
            'path' => ['type' => 'string', 'minLength' => 1],
            'environment' => ['type' => 'string'],
            'content' => ['type' => 'string'],
            'encoding' => ['type' => 'string', 'enum' => ['utf-8', 'base64']],
            'expected_sha256' => ['type' => 'string', 'pattern' => '^[0-9a-f]{64}$'],
            'create' => ['type' => 'boolean'],
        ],
        'rename' => [
            'project' => ['type' => 'string'],
            'path' => ['type' => 'string', 'minLength' => 1],
            'environment' => ['type' => 'string'],
            'expected_sha256' => ['type' => 'string', 'pattern' => '^[0-9a-f]{64}$'],
            'destination' => ['type' => 'string', 'minLength' => 1],
        ],
        'service_control' => [
            'project' => ['type' => 'string'],
            'environment' => ['type' => 'string', 'enum' => ['dev']],
            'service_action' => ['type' => 'string', 'enum' => ['start','stop','restart','status']],
            'unit' => ['type' => 'string', 'enum' => ['blacksheep-deploy-dev.service']],
        ],
        'delete' => [
            'project' => ['type' => 'string'],
            'path' => ['type' => 'string', 'minLength' => 1],
            'environment' => ['type' => 'string'],
            'expected_sha256' => ['type' => 'string', 'pattern' => '^[0-9a-f]{64}$'],
        ],
    ];
}

/** Required fields are fixed by the handler, not selectable by a manifest. */
function bridge_manifest_required_arguments(string $name): array {
    return match ($name) {
        'read' => ['path'],
        'write' => ['path', 'content'],
        'rename' => ['path', 'destination', 'expected_sha256'],
        'delete' => ['path', 'expected_sha256'],
        'service_control' => ['environment', 'service_action', 'unit'],
        default => [],
    };
}

function bridge_manifest_managed(string $name): bool {
    return array_key_exists($name, bridge_manifest_handler_arguments());
}

function bridge_manifest_tools(string $root): array {
    $allowed = bridge_manifest_handler_arguments();
    try {
        $raw = @file_get_contents($root . '/tools.manifest.json');
        if ($raw === false || strlen($raw) > 65536) throw new RuntimeException();
        $manifest = json_decode($raw, false, 32, JSON_THROW_ON_ERROR);
        if (!($manifest instanceof stdClass) || ($manifest->manifestVersion ?? null) !== 1 ||
            array_diff(array_keys((array)$manifest), ['$schema','manifestVersion','tools']) ||
            (property_exists($manifest, '$schema') && !is_string($manifest->{'$schema'})) ||
            !is_array($manifest->tools ?? null) || !array_is_list($manifest->tools) ||
            count($manifest->tools) < 1 || count($manifest->tools) > count($allowed)) {
            throw new RuntimeException();
        }
        $registry = [];
        foreach ($manifest->tools as $entry) {
            if (!($entry instanceof stdClass) ||
                array_diff(array_keys((array)$entry), ['name','description','inputSchema','annotations','x-bridge']) ||
                !is_string($entry->name ?? null) ||
                !array_key_exists($entry->name, $allowed) ||
                array_key_exists($entry->name, $registry) ||
                !is_string($entry->description ?? null) || trim($entry->description) === '') {
                throw new RuntimeException();
            }
            $name = $entry->name;
            $schema = $entry->inputSchema ?? null;
            if (!($schema instanceof stdClass) ||
                array_diff(array_keys((array)$schema), ['type','properties','additionalProperties','required']) ||
                ($schema->type ?? null) !== 'object' ||
                ($schema->additionalProperties ?? null) !== false ||
                !(($schema->properties ?? null) instanceof stdClass)) {
                throw new RuntimeException();
            }
            $properties = (array)$schema->properties;
            $keys = array_keys($properties);
            $expected = $allowed[$name];
            $requiredKeys = bridge_manifest_required_arguments($name);
            $manifestRequired = property_exists($schema, 'required') ? $schema->required : [];
            if (!is_array($manifestRequired) || !array_is_list($manifestRequired) ||
                count($manifestRequired) !== count($requiredKeys)) throw new RuntimeException();
            foreach ($manifestRequired as $field) if (!is_string($field)) throw new RuntimeException();
            sort($manifestRequired);
            sort($requiredKeys);
            if ($manifestRequired !== $requiredKeys) throw new RuntimeException();
            if (array_diff($keys, array_keys($expected)) ||
                array_diff(array_keys($expected), $keys)) throw new RuntimeException();
            foreach ($properties as $key => $property) {
                if (!($property instanceof stdClass) ||
                    (property_exists($property, 'description') && !is_string($property->description))) {
                    throw new RuntimeException();
                }
                $actual = (array)$property;
                unset($actual['description']);
                $required = $expected[$key];
                ksort($actual);
                ksort($required);
                if ($actual !== $required) throw new RuntimeException();
            }
            $settings = $entry->{'x-bridge'} ?? null;
            if (!($settings instanceof stdClass) ||
                array_diff(array_keys((array)$settings), ['enabled','handler','transports','authorization']) ||
                !is_bool($settings->enabled ?? null) ||
                ($settings->handler ?? null) !== $name ||
                ($settings->authorization ?? null) !== 'owner' ||
                !is_array($settings->transports ?? null) ||
                !array_is_list($settings->transports) ||
                !$settings->transports) {
                throw new RuntimeException();
            }
            $seen = [];
            foreach ($settings->transports as $transport) {
                if (!is_string($transport) || !in_array($transport, ['mcp','rest'], true) ||
                    isset($seen[$transport])) throw new RuntimeException();
                $seen[$transport] = true;
            }
            if (property_exists($entry, 'annotations') && !($entry->annotations instanceof stdClass)) {
                throw new RuntimeException();
            }
            // A modifying tool must never advertise itself as read-only or idempotent.
            if (in_array($name, ['write', 'rename', 'delete'], true)) {
                $hints = $entry->annotations ?? null;
                if (!($hints instanceof stdClass) || ($hints->readOnlyHint ?? null) !== false ||
                    ($hints->destructiveHint ?? null) !== true || ($hints->idempotentHint ?? null) !== false ||
                    ($hints->openWorldHint ?? null) !== false) throw new RuntimeException();
            }
            // Preserve the array-based PHP API and object-valued JSON wire properties.
            $tool = (array)$entry;
            $tool['inputSchema'] = (array)$schema;
            $tool['inputSchema']['properties'] = $schema->properties;
            $tool['x-bridge'] = (array)$settings;
            $registry[$name] = $tool;
        }
        // Keep the deployed projects-only manifest valid during this refactor.
        if (!isset($registry['projects'])) throw new RuntimeException();
        return $registry;
    } catch (Throwable $e) {
        throw new RuntimeException('Tool manifest unavailable', 0, $e);
    }
}
function bridge_manifest_definition(string $root, string $name): array {
    $tools = bridge_manifest_tools($root);
    if (!isset($tools[$name])) throw new RuntimeException('Tool manifest unavailable');
    return $tools[$name];
}
/** Compatibility wrapper for existing MCP/REST callers. */
function bridge_manifest_projects(string $root): array {
    return bridge_manifest_definition($root, 'projects');
}

/** Authenticated transport context is supplied by the adapter, never by request arguments. */
function bridge_manifest_execute(string $root, string $name, array $args, string $transport, array $instance, ?array $principal): array {
    if (!bridge_manifest_managed($name)) return ['ok'=>false,'error'=>'Tool unavailable','_http'=>403];
    // The manifest describes discovery only. It cannot veto an authenticated
    // server operation; server permissions and worker checks remain authoritative.
    if (!in_array($transport, ['mcp', 'rest'], true)) {
        return ['ok'=>false,'error'=>'Unsupported transport','_http'=>403];
    }
    if (!bridge_core_allowed($instance, $name)) return ['ok'=>false,'error'=>'Action not authorized','_http'=>403];
    // OAuth currently admits one configured owner account at authorization time.
    // A deployment token is a privileged server credential, not an individual user identity.
    $authorized = $transport === 'mcp'
        ? is_array($principal) && is_string($principal['subject'] ?? null) && $principal['subject'] !== ''
            && is_string($principal['client_id'] ?? null) && ($client = getenv('BRIDGE_OAUTH_CLIENT_ID'))
            && hash_equals($client, $principal['client_id']) && (int)($principal['expires_at'] ?? 0) > time()
        : $transport === 'rest' && ($principal['deployment_token_validated'] ?? false) === true;
    if (!$authorized) return ['ok'=>false,'error'=>'Action not authorized','_http'=>403];
    $properties = bridge_manifest_handler_arguments()[$name];
    foreach (bridge_manifest_required_arguments($name) as $required) {
        if (!array_key_exists($required, $args)) return ['ok'=>false,'error'=>'Invalid tool arguments','_http'=>400];
    }
    foreach ($args as $key=>$value) {
        if (!array_key_exists($key, $properties)) return ['ok'=>false,'error'=>'Invalid tool arguments','_http'=>400];
        $rule = $properties[$key];
        $valid = match ($rule['type']) {
            'string' => is_string($value)
                && (!isset($rule['minLength']) || strlen($value) >= $rule['minLength'])
                && (!isset($rule['enum']) || in_array($value, $rule['enum'], true))
                && (!isset($rule['pattern']) || preg_match('/' . $rule['pattern'] . '/D', $value) === 1),
            'integer' => is_int($value)
                && (!isset($rule['minimum']) || $value >= $rule['minimum'])
                && (!isset($rule['maximum']) || $value <= $rule['maximum']),
            'boolean' => is_bool($value),
            default => false,
        };
        if (!$valid) return ['ok'=>false,'error'=>'Invalid tool arguments','_http'=>400];
    }
    if ($name === 'write') {
        // Creation never overwrites; edits require a version obtained from read.
        // Require exactly one mode, and keep the worker's atomic/hash checks authoritative.
        $creating = ($args['create'] ?? false) === true;
        $hasVersion = array_key_exists('expected_sha256', $args);
        if ($creating === $hasVersion) return ['ok'=>false,'error'=>'Invalid tool arguments','_http'=>400];
    }
    if (isset($args['environment']) && $args['environment'] !== ($instance['environment'] ?? null)) {
        return ['ok'=>false,'error'=>'Environment mismatch','_http'=>400];
    }
    // Fixed handler allowlist: the manifest cannot select arbitrary PHP functions or commands.
    return bridge_core_dispatch($root, ['action'=>$name] + $args);
}

/** Keep the pre-migration interface for the projects tool. */
function bridge_manifest_execute_projects(string $root, array $args, string $transport, array $instance, ?array $principal): array {
    return bridge_manifest_execute($root, 'projects', $args, $transport, $instance, $principal);
}
