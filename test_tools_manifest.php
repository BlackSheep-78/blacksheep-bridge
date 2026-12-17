<?php
declare(strict_types=1);

// Standalone manifest loader/executor regression tests. No network, server, secrets or worker needed.
// Usage: php test_tools_manifest.php [path/to/tools_manifest.php]
// MCP discovery/routing: php test_tools_manifest.php --mcp-core [path/to/bridge_core.php]
if (PHP_SAPI !== 'cli') {
    http_response_code(403);
    exit(1);
}
$mcpMode = ($argv[1] ?? null) === '--mcp-core';
$loader = $mcpMode
    ? ($argv[2] ?? __DIR__ . '/lib/bridge_core.php')
    : ($argv[1] ?? __DIR__ . '/lib/tools_manifest.php');
if (!is_file($loader)) {
    fwrite(STDERR, "Loader not found: $loader\n");
    exit(2);
}

$GLOBALS['dispatch_calls'] = [];
if (!$mcpMode) {
    function bridge_core_allowed(array $instance, string $action): bool {
        return in_array($action, ['projects', 'list'], true)
            && in_array($action, $instance['permissions'] ?? [], true);
    }
    function bridge_core_dispatch(string $root, array $payload): array {
        $GLOBALS['dispatch_calls'][] = [$root, $payload];
        return ['ok' => true, 'payload' => $payload];
    }
}
require_once $loader;

function check(bool $condition, string $message = 'Check failed'): void {
    if (!$condition) throw new RuntimeException($message);
}
function makeTool(string $name, bool $enabled = true, array $transports = ['mcp', 'rest']): array {
    $properties = [];
    if ($name === 'list') {
        $properties['project'] = ['type' => 'string', 'description' => 'Optional registered project.'];
        $properties['path'] = ['type' => 'string', 'description' => 'Optional relative directory.'];
    }
    $properties['environment'] = ['type' => 'string', 'description' => 'Optional environment; must match this Bridge instance.'];
    if ($name === 'list') {
        $properties['offset'] = ['type' => 'integer', 'minimum' => 0];
        $properties['limit'] = ['type' => 'integer', 'minimum' => 1, 'maximum' => 500];
    }
    return [
        'name' => $name,
        'description' => 'Read-only Bridge ' . $name . ' tool.',
        'inputSchema' => ['type' => 'object', 'properties' => $properties, 'additionalProperties' => false],
        'annotations' => ['readOnlyHint' => true, 'destructiveHint' => false, 'idempotentHint' => true, 'openWorldHint' => false],
        'x-bridge' => ['enabled' => $enabled, 'handler' => $name, 'transports' => $transports, 'authorization' => 'owner'],
    ];
}
function makeManifest(array $tools): array {
    return ['$schema' => './tools.manifest.schema.json', 'manifestVersion' => 1, 'tools' => $tools];
}
function saveRaw(string $root, string $raw): void {
    check(file_put_contents($root . '/tools.manifest.json', $raw) === strlen($raw), 'Could not write fixture');
}
function saveFixture(string $root, array $fixture): void {
    saveRaw($root, json_encode($fixture, JSON_PRETTY_PRINT | JSON_THROW_ON_ERROR));
}
function expectRejected(callable $fn): void {
    try {
        $fn();
    } catch (RuntimeException $e) {
        check($e->getMessage() === 'Tool manifest unavailable', 'Unexpected rejection: ' . $e->getMessage());
        return;
    }
    throw new RuntimeException('Invalid manifest was accepted');
}
function expectStatus(array $result, int $status, string $error): void {
    check(($result['ok'] ?? null) === false, 'Expected failure');
    check(($result['_http'] ?? null) === $status, 'Unexpected HTTP status: ' . json_encode($result));
    check(($result['error'] ?? null) === $error, 'Unexpected error: ' . json_encode($result));
    check($GLOBALS['dispatch_calls'] === [], 'Rejected request reached worker dispatch');
}
function expectDispatch(array $result, string $root, array $payload): void {
    check($result === ['ok' => true, 'payload' => $payload], 'Unexpected dispatch result');
    check($GLOBALS['dispatch_calls'] === [[$root, $payload]], 'Incorrect worker dispatch calls');
}

$root = sys_get_temp_dir() . '/bridge-manifest-' . bin2hex(random_bytes(12));
if (!mkdir($root, 0700)) {
    fwrite(STDERR, "Could not create fixture directory\n");
    exit(2);
}
$priorClient = getenv('BRIDGE_OAUTH_CLIENT_ID');
$priorLegacyGate = getenv('BRIDGE_OAUTH_ALLOW_ACTIONS');
putenv('BRIDGE_OAUTH_CLIENT_ID=bridge-fixture-client');
$projects = makeTool('projects');
$list = makeTool('list');
$valid = makeManifest([$projects]);
$validTwo = makeManifest([$projects, $list]);
$instance = ['environment' => 'dev', 'permissions' => ['projects', 'list']];
$mcp = ['subject' => 'fixture-owner', 'client_id' => 'bridge-fixture-client', 'expires_at' => time() + 3600];
$rest = ['deployment_token_validated' => true];
$passed = 0;
$failed = 0;

function runCase(string $name, callable $fn): void {
    global $passed, $failed;
    $GLOBALS['dispatch_calls'] = [];
    try {
        $fn();
        ++$passed;
        fwrite(STDOUT, "PASS  $name\n");
    } catch (Throwable $e) {
        ++$failed;
        fwrite(STDERR, "FAIL  $name: " . $e->getMessage() . "\n");
    }
}

function saveInstance(string $root, array $permissions): void {
    $dir = $root . '/var/config';
    if (!is_dir($dir)) check(mkdir($dir, 0700, true), 'Could not create instance fixture directory');
    check(file_put_contents($dir . '/instance.json', json_encode([
        'schema_version'=>4,
        'application_root'=>$root,
        'environment'=>'dev',
        'permissions'=>$permissions,
    ], JSON_THROW_ON_ERROR)) !== false, 'Could not write instance fixture');
}
function mcpToolNames(string $root): array {
    return array_column(bridge_core_mcp_tools($root), 'name');
}
function expectMcpManagedFailure(array $reply, int $status, string $error): void {
    check(($reply['isError'] ?? null) === true, 'MCP error flag missing: ' . json_encode($reply));
    check(is_string($reply['text'] ?? null), 'MCP result text missing');
    expectStatus(json_decode($reply['text'], true, 32, JSON_THROW_ON_ERROR), $status, $error);
}

try {
    if ($mcpMode) {
        // The real core owns dispatch in this mode. Only discovery and requests rejected
        // before any dispatch are exercised; the executor tests below use the stub worker.
        // Deliberately enable the legacy gate in rejection tests to detect managed fallback.
        putenv('BRIDGE_OAUTH_ALLOW_ACTIONS=1');
        saveInstance($root, ['projects','list','scan','read','write']);
        runCase('MCP discovery projects-only manifest does not advertise list through legacy path', function () use ($root, $valid) {
            saveFixture($root, $valid);
            $names = mcpToolNames($root);
            check(in_array('projects', $names, true));
            check(!in_array('list', $names, true));
            check(in_array('scan', $names, true), 'Legacy tool discovery changed');
        });
        runCase('MCP discovery advertises list once with manifest schema, no internal settings', function () use ($root, $validTwo) {
            saveFixture($root, $validTwo);
            $tools = bridge_core_mcp_tools($root);
            $listed = array_values(array_filter($tools, fn($tool) => ($tool['name'] ?? null) === 'list'));
            check(count($listed) === 1, 'Expected exactly one list tool');
            check(!array_key_exists('x-bridge', $listed[0]), 'Leaked internal transport settings');
            check($listed[0]['inputSchema']['additionalProperties'] === false);
            $properties = (array)$listed[0]['inputSchema']['properties'];
            check(array_keys($properties) === ['project','path','environment','offset','limit']);
            check($properties['offset']->type === 'integer' && $properties['offset']->minimum === 0);
            check($properties['limit']->type === 'integer' && $properties['limit']->maximum === 500);
        });
        runCase('MCP discovery hides disabled or REST-only managed list', function () use ($root, $projects) {
            foreach ([makeTool('list', false), makeTool('list', true, ['rest'])] as $listTool) {
                saveFixture($root, makeManifest([$projects, $listTool]));
                check(!in_array('list', mcpToolNames($root), true));
            }
        });
        runCase('MCP discovery hides list without instance permission', function () use ($root, $validTwo) {
            saveFixture($root, $validTwo);
            saveInstance($root, ['projects','scan']);
            $names = mcpToolNames($root);
            check(in_array('projects', $names, true));
            check(!in_array('list', $names, true));
            saveInstance($root, ['projects','list','scan','read','write']);
        });
        runCase('MCP discovery hides managed tools without valid instance configuration', function () use ($root, $validTwo) {
            saveFixture($root, $validTwo);
            unlink($root . '/var/config/instance.json');
            $names = mcpToolNames($root);
            check(!in_array('projects', $names, true));
            check(!in_array('list', $names, true));
            saveInstance($root, ['projects','list','scan','read','write']);
        });
        runCase('MCP discovery cannot expose managed tools from malformed manifest', function () use ($root) {
            saveRaw($root, '{bad json');
            try {
                $names = mcpToolNames($root);
                check(!in_array('projects', $names, true) && !in_array('list', $names, true));
            } catch (RuntimeException $e) {
                check($e->getMessage() === 'Tool manifest unavailable', 'Unexpected malformed-manifest error');
            }
        });
        runCase('MCP absent list fails closed even when legacy gate is enabled', function () use ($root, $valid, $mcp) {
            saveFixture($root, $valid);
            expectMcpManagedFailure(bridge_core_mcp_call($root, 'list', [], $mcp), 403, 'Tool unavailable');
        });
        runCase('MCP disabled and REST-only list never falls back to legacy execution', function () use ($root, $projects, $mcp) {
            foreach ([makeTool('list', false), makeTool('list', true, ['rest'])] as $listTool) {
                saveFixture($root, makeManifest([$projects, $listTool]));
                expectMcpManagedFailure(bridge_core_mcp_call($root, 'list', [], $mcp), 403, 'Tool disabled for this transport');
            }
        });
        runCase('MCP malformed registry rejects managed list even with legacy gate enabled', function () use ($root, $mcp) {
            saveRaw($root, '{bad json');
            expectMcpManagedFailure(bridge_core_mcp_call($root, 'list', [], $mcp), 503, 'Tool manifest unavailable');
        });
        runCase('MCP list validates args and principal before any worker dispatch', function () use ($root, $validTwo, $mcp) {
            saveFixture($root, $validTwo);
            expectMcpManagedFailure(bridge_core_mcp_call($root, 'list', ['action'=>'read'], $mcp), 400, 'Invalid tool arguments');
            expectMcpManagedFailure(bridge_core_mcp_call($root, 'list', ['limit'=>501], $mcp), 400, 'Invalid tool arguments');
            expectMcpManagedFailure(bridge_core_mcp_call($root, 'list', [], null), 403, 'Action not authorized');
        });
        runCase('MCP instance permissions reject list before managed executor', function () use ($root, $validTwo, $mcp) {
            saveFixture($root, $validTwo);
            saveInstance($root, ['projects','scan']);
            check(bridge_core_mcp_call($root, 'list', [], $mcp) === ['error'=>'Action not authorized']);
            saveInstance($root, ['projects','list','scan','read','write']);
        });
        runCase('MCP unmigrated actions retain the legacy execution gate', function () use ($root, $validTwo, $mcp) {
            saveFixture($root, $validTwo);
            putenv('BRIDGE_OAUTH_ALLOW_ACTIONS=0');
            check(bridge_core_mcp_call($root, 'scan', [], $mcp) === ['error'=>'OAuth Bridge execution not enabled']);
            putenv('BRIDGE_OAUTH_ALLOW_ACTIONS=1');
        });
    } else {
    runCase('projects-only manifest; compatibility wrapper and JSON object shape', function () use ($root, $valid, $projects) {
        saveFixture($root, $valid);
        $registry = bridge_manifest_tools($root);
        check(array_keys($registry) === ['projects']);
        $tool = bridge_manifest_projects($root);
        check($tool['name'] === 'projects');
        check($tool['inputSchema']['properties'] instanceof stdClass, 'MCP properties must serialize as object');
        check(is_array($tool['x-bridge']), 'Existing transport expects array settings');
        check(json_decode(json_encode($tool, JSON_THROW_ON_ERROR), true, 32, JSON_THROW_ON_ERROR) === $projects);
        check(bridge_manifest_definition($root, 'projects') == $tool);
        expectRejected(fn() => bridge_manifest_definition($root, 'list'));
    });
    runCase('projects and list recognized', function () use ($root, $validTwo) {
        saveFixture($root, $validTwo);
        $registry = bridge_manifest_tools($root);
        check(array_keys($registry) === ['projects', 'list']);
        check(bridge_manifest_definition($root, 'list')['x-bridge']['handler'] === 'list');
        check(array_keys((array)$registry['list']['inputSchema']['properties']) === ['project', 'path', 'environment', 'offset', 'limit']);
        check($registry['list']['inputSchema']['properties']->offset->minimum === 0);
        check($registry['list']['inputSchema']['properties']->limit->minimum === 1);
        check($registry['list']['inputSchema']['properties']->limit->maximum === 500);
    });
    runCase('tool and argument order not relied upon', function () use ($root, $projects, $list) {
        $list['inputSchema']['properties'] = array_reverse($list['inputSchema']['properties'], true);
        saveFixture($root, makeManifest([$list, $projects]));
        check(array_keys(bridge_manifest_tools($root)) === ['list', 'projects']);
        check(bridge_manifest_projects($root)['name'] === 'projects');
    });
    runCase('optional annotations absent or empty object accepted', function () use ($root, $projects, $list) {
        unset($projects['annotations']);
        $list['annotations'] = (object)[];
        saveFixture($root, makeManifest([$projects, $list]));
        $registry = bridge_manifest_tools($root);
        check(!array_key_exists('annotations', $registry['projects']));
        check($registry['list']['annotations'] instanceof stdClass);
    });
    runCase('disabled registry entry remains visible to loaders', function () use ($root, $projects) {
        saveFixture($root, makeManifest([$projects, makeTool('list', false)]));
        check(bridge_manifest_definition($root, 'list')['x-bridge']['enabled'] === false);
    });
    runCase('unknown tool lookup rejected', function () use ($root, $validTwo) {
        saveFixture($root, $validTwo);
        expectRejected(fn() => bridge_manifest_definition($root, 'execute'));
    });
    runCase('managed action classification does not depend on registry', function () {
        check(bridge_manifest_managed('projects'));
        check(bridge_manifest_managed('list'));
        foreach (['scan','read','write','deploy','bridge_info','LIST',''] as $name) {
            check(!bridge_manifest_managed($name), 'Unexpected managed action: ' . $name);
        }
    });

    $invalidRaw = [
        'invalid JSON' => '{',
        'JSON null' => 'null',
        'JSON list root' => '[]',
        'manifest too large' => str_repeat(' ', 65537),
        'tools object not array' => '{"manifestVersion":1,"tools":{"0":{}}}',
    ];
    foreach ($invalidRaw as $name => $raw) {
        runCase('reject ' . $name, function () use ($root, $raw) {
            saveRaw($root, $raw);
            expectRejected(fn() => bridge_manifest_tools($root));
        });
    }
    runCase('reject missing manifest', function () use ($root) {
        if (is_file($root . '/tools.manifest.json')) unlink($root . '/tools.manifest.json');
        expectRejected(fn() => bridge_manifest_tools($root));
    });

    $badCases = [
        'wrong manifest version' => array_replace($valid, ['manifestVersion' => 2]),
        'string manifest version' => array_replace($valid, ['manifestVersion' => '1']),
        'unknown root field' => $valid + ['extra' => true],
        'invalid schema link' => array_replace($valid, ['$schema' => false]),
        'no tools' => makeManifest([]),
        'missing projects' => makeManifest([$list]),
        'duplicate tool name' => makeManifest([$projects, $projects]),
        'unknown tool name' => makeManifest([$projects, makeTool('execute')]),
        'too many tools' => makeManifest([$projects, $list, $projects]),
        'unknown tool field' => makeManifest([$projects + ['command' => 'whoami']]),
        'empty description' => makeManifest([array_replace($projects, ['description' => '  '])]),
        'annotations array' => makeManifest([array_replace($projects, ['annotations' => []])]),
        'annotations null' => makeManifest([array_replace($projects, ['annotations' => null])]),
        'schema array' => makeManifest([array_replace($projects, ['inputSchema' => []])]),
    ];
    foreach ([
        'mismatched handler' => ['handler' => 'list'],
        'unknown handler' => ['handler' => 'system'],
        'wrong authorization' => ['authorization' => 'everyone'],
        'non-boolean enabled' => ['enabled' => 1],
        'unknown transport' => ['transports' => ['sftp']],
        'duplicate transport' => ['transports' => ['rest', 'rest']],
        'empty transports' => ['transports' => []],
        'transport object' => ['transports' => (object)['rest' => 'rest']],
        'non-string transport' => ['transports' => [10]],
        'unknown settings field' => ['exec' => '/bin/sh'],
    ] as $name => $settings) {
        $tool = $projects;
        $tool['x-bridge'] = array_replace($projects['x-bridge'], $settings);
        $badCases[$name] = makeManifest([$tool]);
    }
    foreach ([
        'allows additional arguments' => ['additionalProperties' => true],
        'wrong input type' => ['type' => 'array'],
        'unknown input schema field' => ['required' => ['environment']],
        'unknown argument' => ['properties' => ['environment' => ['type' => 'string'], 'action' => ['type' => 'string']]],
        'missing required schema property' => ['properties' => (object)[]],
        'properties list' => ['properties' => [['type' => 'string']]],
        'non-string argument type' => ['properties' => ['environment' => ['type' => 'integer']]],
        'invalid argument description' => ['properties' => ['environment' => ['type' => 'string', 'description' => 123]]],
        'unknown property schema field' => ['properties' => ['environment' => ['type' => 'string', 'default' => 'dev']]],
    ] as $name => $schema) {
        $tool = $projects;
        $tool['inputSchema'] = array_replace($projects['inputSchema'], $schema);
        $badCases[$name] = makeManifest([$tool]);
    }
    foreach ($badCases as $name => $fixture) {
        runCase('reject ' . $name, function () use ($root, $fixture) {
            saveFixture($root, $fixture);
            expectRejected(fn() => bridge_manifest_tools($root));
        });
    }
    foreach ([
        'offset not an integer schema' => ['offset' => ['type' => 'string']],
        'offset permits negative values' => ['offset' => ['type' => 'integer', 'minimum' => -1]],
        'limit permits zero' => ['limit' => ['type' => 'integer', 'minimum' => 0, 'maximum' => 500]],
        'limit exceeds worker maximum' => ['limit' => ['type' => 'integer', 'minimum' => 1, 'maximum' => 501]],
        'list schema allows unexpected arguments' => ['recursive' => ['type' => 'string']],
    ] as $name => $properties) {
        runCase('reject ' . $name, function () use ($root, $projects, $list, $properties) {
            $tool = $list;
            $tool['inputSchema']['properties'] = array_replace($list['inputSchema']['properties'], $properties);
            saveFixture($root, makeManifest([$projects, $tool]));
            expectRejected(fn() => bridge_manifest_tools($root));
        });
    }

    runCase('projects MCP valid dispatch without args', function () use ($root, $valid, $instance, $mcp) {
        saveFixture($root, $valid);
        expectDispatch(bridge_manifest_execute_projects($root, [], 'mcp', $instance, $mcp), $root, ['action' => 'projects']);
    });
    runCase('projects MCP valid dispatch with args and two-tool candidate', function () use ($root, $validTwo, $instance, $mcp) {
        saveFixture($root, $validTwo);
        expectDispatch(bridge_manifest_execute_projects($root, ['environment' => 'dev'], 'mcp', $instance, $mcp), $root, ['action' => 'projects', 'environment' => 'dev']);
    });
    runCase('projects REST valid dispatch with args', function () use ($root, $valid, $instance, $rest) {
        saveFixture($root, $valid);
        expectDispatch(bridge_manifest_execute_projects($root, ['environment' => 'dev'], 'rest', $instance, $rest), $root, ['action' => 'projects', 'environment' => 'dev']);
    });
    runCase('projects REST valid dispatch without args and two-tool candidate', function () use ($root, $validTwo, $instance, $rest) {
        saveFixture($root, $validTwo);
        expectDispatch(bridge_manifest_execute_projects($root, [], 'rest', $instance, $rest), $root, ['action' => 'projects']);
    });
    foreach (['mcp' => $mcp, 'rest' => $rest] as $transport => $principal) {
        runCase("projects $transport disabled", function () use ($root, $instance, $transport, $principal) {
            saveFixture($root, makeManifest([makeTool('projects', false)]));
            expectStatus(bridge_manifest_execute_projects($root, [], $transport, $instance, $principal), 403, 'Tool disabled for this transport');
        });
        runCase("projects $transport omitted in transports", function () use ($root, $instance, $transport, $principal) {
            saveFixture($root, makeManifest([makeTool('projects', true, [$transport === 'mcp' ? 'rest' : 'mcp'])]));
            expectStatus(bridge_manifest_execute_projects($root, [], $transport, $instance, $principal), 403, 'Tool disabled for this transport');
        });
        runCase("projects $transport denied by instance", function () use ($root, $valid, $instance, $transport, $principal) {
            saveFixture($root, $valid);
            $instance['permissions'] = ['list'];
            expectStatus(bridge_manifest_execute_projects($root, [], $transport, $instance, $principal), 403, 'Action not authorized');
        });
        runCase("projects $transport missing principal", function () use ($root, $valid, $instance, $transport) {
            saveFixture($root, $valid);
            expectStatus(bridge_manifest_execute_projects($root, [], $transport, $instance, null), 403, 'Action not authorized');
        });
        foreach ([['action'=>'list'], ['path'=>'some/path'], ['environment'=>7], ['environment'=>null]] as $i => $args) {
            runCase("projects $transport rejects invalid args #" . ($i + 1), function () use ($root, $valid, $instance, $transport, $principal, $args) {
                saveFixture($root, $valid);
                expectStatus(bridge_manifest_execute_projects($root, $args, $transport, $instance, $principal), 400, 'Invalid tool arguments');
            });
        }
        runCase("projects $transport rejects mismatched environment", function () use ($root, $valid, $instance, $transport, $principal) {
            saveFixture($root, $valid);
            expectStatus(bridge_manifest_execute_projects($root, ['environment'=>'live'], $transport, $instance, $principal), 400, 'Environment mismatch');
        });
        runCase("projects $transport rejects malformed manifest without dispatch", function () use ($root, $instance, $transport, $principal) {
            saveRaw($root, '{bad json');
            expectStatus(bridge_manifest_execute_projects($root, [], $transport, $instance, $principal), 503, 'Tool manifest unavailable');
        });
    }
    foreach ([
        'wrong client' => array_replace($mcp, ['client_id'=>'other-client']),
        'expired token' => array_replace($mcp, ['expires_at'=>time()-1]),
        'empty subject' => array_replace($mcp, ['subject'=>'']),
        'deployment token principal is not MCP OAuth' => $rest,
    ] as $name => $principal) {
        runCase('projects MCP rejects ' . $name, function () use ($root, $valid, $instance, $principal) {
            saveFixture($root, $valid);
            expectStatus(bridge_manifest_execute_projects($root, [], 'mcp', $instance, $principal), 403, 'Action not authorized');
        });
    }
    foreach ([
        'invalid deployment token' => ['deployment_token_validated'=>false],
        'truthy string is not a validated deployment token' => ['deployment_token_validated'=>'true'],
        'OAuth principal is not a REST deployment token' => $mcp,
    ] as $name => $principal) {
        runCase('projects REST rejects ' . $name, function () use ($root, $valid, $instance, $principal) {
            saveFixture($root, $valid);
            expectStatus(bridge_manifest_execute_projects($root, [], 'rest', $instance, $principal), 403, 'Action not authorized');
        });
    }
    runCase('unknown transport rejected', function () use ($root, $valid, $instance, $rest) {
        saveFixture($root, $valid);
        expectStatus(bridge_manifest_execute_projects($root, [], 'local', $instance, $rest), 403, 'Tool disabled for this transport');
    });

    // Generic list execution must share the same authorization gate as projects;
    // rejected requests must never make it to the worker or a legacy path.
    foreach (['mcp' => $mcp, 'rest' => $rest] as $transport => $principal) {
        runCase("generic projects $transport dispatch matches wrapper", function () use ($root, $validTwo, $transport, $instance, $principal) {
            saveFixture($root, $validTwo);
            expectDispatch(bridge_manifest_execute($root, 'projects', ['environment'=>'dev'], $transport, $instance, $principal), $root, ['action'=>'projects','environment'=>'dev']);
        });
        runCase("list $transport dispatch with no arguments", function () use ($root, $validTwo, $transport, $instance, $principal) {
            saveFixture($root, $validTwo);
            expectDispatch(bridge_manifest_execute($root, 'list', [], $transport, $instance, $principal), $root, ['action'=>'list']);
        });
        runCase("list $transport dispatch retains project, directory and integer paging", function () use ($root, $validTwo, $transport, $instance, $principal) {
            saveFixture($root, $validTwo);
            $args = ['project'=>'blacksheep-bridge','path'=>'lib','environment'=>'dev','offset'=>12,'limit'=>34];
            expectDispatch(bridge_manifest_execute($root, 'list', $args, $transport, $instance, $principal), $root, ['action'=>'list'] + $args);
        });
        foreach ([['offset'=>0,'limit'=>1], ['path'=>'','offset'=>1,'limit'=>500], ['path'=>'.']] as $i => $args) {
            runCase("list $transport valid bounds #" . ($i+1), function () use ($root, $validTwo, $transport, $instance, $principal, $args) {
                saveFixture($root, $validTwo);
                expectDispatch(bridge_manifest_execute($root, 'list', $args, $transport, $instance, $principal), $root, ['action'=>'list'] + $args);
            });
        }
        runCase("list $transport absent from projects-only manifest", function () use ($root, $valid, $transport, $instance, $principal) {
            saveFixture($root, $valid);
            expectStatus(bridge_manifest_execute($root, 'list', [], $transport, $instance, $principal), 403, 'Tool unavailable');
        });
        runCase("unmanaged scan $transport refused by generic executor", function () use ($root, $validTwo, $transport, $instance, $principal) {
            saveFixture($root, $validTwo);
            $instance['permissions'][] = 'scan';
            expectStatus(bridge_manifest_execute($root, 'scan', [], $transport, $instance, $principal), 403, 'Tool unavailable');
        });
        runCase("list $transport disabled in manifest", function () use ($root, $projects, $transport, $instance, $principal) {
            saveFixture($root, makeManifest([$projects, makeTool('list', false)]));
            expectStatus(bridge_manifest_execute($root, 'list', [], $transport, $instance, $principal), 403, 'Tool disabled for this transport');
        });
        runCase("list $transport omitted in transports", function () use ($root, $projects, $transport, $instance, $principal) {
            saveFixture($root, makeManifest([$projects, makeTool('list', true, [$transport === 'mcp' ? 'rest' : 'mcp'])]));
            expectStatus(bridge_manifest_execute($root, 'list', [], $transport, $instance, $principal), 403, 'Tool disabled for this transport');
        });
        runCase("list $transport denied by instance", function () use ($root, $validTwo, $transport, $instance, $principal) {
            saveFixture($root, $validTwo);
            $instance['permissions'] = ['projects'];
            expectStatus(bridge_manifest_execute($root, 'list', [], $transport, $instance, $principal), 403, 'Action not authorized');
        });
        runCase("list $transport missing principal", function () use ($root, $validTwo, $transport, $instance) {
            saveFixture($root, $validTwo);
            expectStatus(bridge_manifest_execute($root, 'list', [], $transport, $instance, null), 403, 'Action not authorized');
        });
        foreach ([
            'caller-supplied action' => ['action'=>'read'],
            'unexpected recursive flag' => ['recursive'=>true],
            'non-string project' => ['project'=>1],
            'non-string path' => ['path'=>['lib']],
            'null path' => ['path'=>null],
            'non-string environment' => ['environment'=>7],
            'negative offset' => ['offset'=>-1],
            'string offset' => ['offset'=>'1'],
            'floating offset' => ['offset'=>1.0],
            'boolean offset' => ['offset'=>true],
            'zero limit' => ['limit'=>0],
            'excessive limit' => ['limit'=>501],
            'string limit' => ['limit'=>'10'],
            'floating limit' => ['limit'=>10.0],
            'null limit' => ['limit'=>null],
            'caller-supplied principal' => ['principal'=>['deployment_token_validated'=>true]],
        ] as $label => $args) {
            runCase("list $transport rejects $label", function () use ($root, $validTwo, $transport, $instance, $principal, $args) {
                saveFixture($root, $validTwo);
                expectStatus(bridge_manifest_execute($root, 'list', $args, $transport, $instance, $principal), 400, 'Invalid tool arguments');
            });
        }
        runCase("list $transport rejects mismatched environment", function () use ($root, $validTwo, $transport, $instance, $principal) {
            saveFixture($root, $validTwo);
            expectStatus(bridge_manifest_execute($root, 'list', ['environment'=>'live'], $transport, $instance, $principal), 400, 'Environment mismatch');
        });
        runCase("list $transport rejects malformed manifest without dispatch", function () use ($root, $transport, $instance, $principal) {
            saveRaw($root, '{bad json');
            expectStatus(bridge_manifest_execute($root, 'list', [], $transport, $instance, $principal), 503, 'Tool manifest unavailable');
        });
    }
    foreach ([
        'wrong client' => array_replace($mcp, ['client_id'=>'other-client']),
        'expired token' => array_replace($mcp, ['expires_at'=>time()-1]),
        'empty subject' => array_replace($mcp, ['subject'=>'']),
        'deployment token principal is not MCP OAuth' => $rest,
    ] as $label => $principal) {
        runCase('list MCP rejects ' . $label, function () use ($root, $validTwo, $instance, $principal) {
            saveFixture($root, $validTwo);
            expectStatus(bridge_manifest_execute($root, 'list', [], 'mcp', $instance, $principal), 403, 'Action not authorized');
        });
    }
    foreach ([
        'invalid deployment token' => ['deployment_token_validated'=>false],
        'truthy string is not a validated deployment token' => ['deployment_token_validated'=>'true'],
        'OAuth principal is not a REST deployment token' => $mcp,
    ] as $label => $principal) {
        runCase('list REST rejects ' . $label, function () use ($root, $validTwo, $instance, $principal) {
            saveFixture($root, $validTwo);
            expectStatus(bridge_manifest_execute($root, 'list', [], 'rest', $instance, $principal), 403, 'Action not authorized');
        });
    }
    runCase('list unknown transport rejected', function () use ($root, $validTwo, $instance, $rest) {
        saveFixture($root, $validTwo);
        expectStatus(bridge_manifest_execute($root, 'list', [], 'local', $instance, $rest), 403, 'Tool disabled for this transport');
    });
    }
} finally {
    if (is_file($root . '/tools.manifest.json')) unlink($root . '/tools.manifest.json');
    if (is_file($root . '/var/config/instance.json')) unlink($root . '/var/config/instance.json');
    if (is_dir($root . '/var/config')) rmdir($root . '/var/config');
    if (is_dir($root . '/var')) rmdir($root . '/var');
    rmdir($root);
    putenv($priorClient === false ? 'BRIDGE_OAUTH_CLIENT_ID' : 'BRIDGE_OAUTH_CLIENT_ID=' . $priorClient);
    putenv($priorLegacyGate === false ? 'BRIDGE_OAUTH_ALLOW_ACTIONS' : 'BRIDGE_OAUTH_ALLOW_ACTIONS=' . $priorLegacyGate);
}
fwrite(STDOUT, "\n$passed passed, $failed failed\n");
exit($failed === 0 ? 0 : 1);
