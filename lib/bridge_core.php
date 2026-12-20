<?php
declare(strict_types=1);
require_once __DIR__ . '/tools_manifest.php';
require_once __DIR__ . '/oauth_execution_policy.php';
function bridge_core_dev_test_suite_allowed(string $suite, ?string $project): bool {
    return ($suite === 'acceptance' && $project === 'blacksheep-bridge') || $suite === 'internal' || $suite === 'playbook' || ($suite === 'worktree_syntax' && $project === 'blacksheep-storm');
}

/**
 * Shared Bridge application transport. Both REST and MCP adapters may call
 * this function only AFTER their own authentication and authorization checks.
 */
function bridge_core_dispatch(string $root, array $payload): array {
    $socket = @stream_socket_client('unix://' . $root . '/var/run/deploy/deploy.sock', $errno, $errstr, 3);
    if (!$socket) return ['ok'=>false, 'error'=>'Deployment manager unavailable', '_http'=>503];
    stream_set_timeout($socket, 15);
    $json = json_encode($payload, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES);
    if ($json === false) { fclose($socket); return ['ok'=>false,'error'=>'Invalid payload','_http'=>400]; }
    $wire = $json . "\n";
    $offset = 0;
    while ($offset < strlen($wire)) {
        $n = fwrite($socket, substr($wire, $offset));
        if ($n === false || $n === 0) { fclose($socket); return ['ok'=>false,'error'=>'Deployment request failed','_http'=>502]; }
        $offset += $n;
    }
    $response = fgets($socket, 2097152);
    fclose($socket);
    $result = $response === false ? null : json_decode($response, true);
    if (!is_array($result)) return ['ok'=>false,'error'=>'Invalid deployment response','_http'=>502];
    return $result;
}
function bridge_core_public_info(): string {
    return 'Black Sheep Bridge MCP adapter is responding. Private Bridge tools require OAuth and authorization.';
}

function bridge_core_parameters(string $bridgeEnvironment): array { return array('projects' => array('action' => 'projects'),
                    'files' => array('actions' => array('list','scan','read','search','write','mkdir'), 'scope' => 'Configured root; project optionally selects a registered repository. Available only when listed in actions.',
                        'read' => array('action'=>'read','path'=>'relative/path'),
                        'write' => array('action'=>'write','path'=>'relative/path','content'=>'UTF-8 text or base64','encoding'=>'utf-8 or base64','expected_sha256'=>'Hash returned by read; new files instead require create=true')),
                    'git' => array('diff' => array('action'=>'diff','project'=>'registered project','paths'=>array('selected/file')),
                        'commit' => array('action'=>'commit','paths'=>array('selected/file'),'expected_head'=>'from diff','expected_snapshot'=>'from diff','message'=>'commit message','author'=>array('name'=>'author name','email'=>'author email')),
                        'push' => array('action'=>'push','expected_head'=>'exact commit to publish')),
                    'clone_repository' => array('action'=>'clone_repository','project'=>'blacksheep-bridge','owner'=>'GitHub account login','name'=>'existing-repository','description'=>'Clone an existing repository into this instance repository root and register it. Returns job_id. Automatically provisions an environment-specific deploy key (read-only for deployment profile). Requires protected GitHub credential, repository admin permission and verified GitHub host key. Refuses existing folders or registrations; never configures Apache.'),
                    'create_repository' => array('action'=>'create_repository','project'=>'blacksheep-bridge','owner'=>'GitHub account login','name'=>'new-repository','private'=>true,'description'=>'Optional description; private defaults to true. Returns job_id. Requires protected server GitHub authorization; creates repository, per-repo deploy key, clone and registration. It does not configure a website.'),
                    'pull' => array('action' => 'pull', 'environment' => $bridgeEnvironment, 'project' => 'Registered name returned by projects'),
                    'test' => array('action' => 'test', 'environment' => $bridgeEnvironment, 'suite' => 'internal (default) or acceptance', 'commit' => 'Required for internal tests only: full commit hash from this instance pull',
                        'acceptance_example' => array('action'=>'test','project'=>'blacksheep-bridge','suite'=>'acceptance','playbook'=>'acceptance-tests/all-tests.json','group'=>'dev'),
                        'acceptance_parameters' => array('playbook'=>'Repository-relative JSON file inside acceptance-tests; defaults to all-tests.json', 'group'=>'Optional named recipe from that playbook; omitted uses its default', 'include_live'=>'Boolean, default false; explicitly true to include live hosts', 'dry_run'=>'Boolean, default false; show selection without running tests'),
                        'acceptance_result' => 'Returns job_id; poll status for state, log_tail, results summary, and bounded per-case reports. Test and host selection belongs to the playbook, not the API.'),
                    'install' => array('action' => 'install', 'environment' => $bridgeEnvironment, 'project' => 'blacksheep-bridge only, within this instance', 'commit' => 'Required: full 40-character commit hash from successful pull'),
                    'status' => array('action' => 'status', 'project' => 'Same project used to submit the job', 'job_id' => 'Required: 32-character job ID from pull/install')); }

function bridge_core_actions(): array {
    return ['projects','list','scan','read','search','write','mkdir','rename','delete','service_control','git_status','git_history','diff','commit','push','pull','clone_repository','create_repository','test','install','status'];
}
function bridge_core_allowed(array $instance, string $action): bool {
    return in_array($action, bridge_core_actions(), true) && in_array($action, $instance['permissions'] ?? [], true);
}
function bridge_core_mcp_tools(string $root): array {
    $tools = [];
    foreach (['bridge_info'=>'Return non-sensitive adapter information.', 'private_ping'=>'Return synthetic authenticated data.', 'oauth_status'=>'Verify OAuth authentication.'] as $name=>$description) {
        $tools[] = ['name'=>$name,'description'=>$description,'inputSchema'=>['type'=>'object','properties'=>(object)[],'additionalProperties'=>false]];
    }
    $instance = bridge_core_instance($root);
    foreach (bridge_core_actions() as $action) {
        if (bridge_manifest_managed($action)) {
            // Tool discovery comes from the fixed server API contract, never
            // from a project-specific manifest or its validation state.
            if ($instance !== null && bridge_core_allowed($instance, $action)) {
                $properties = bridge_manifest_handler_arguments()[$action];
                $tools[] = [
                    'name' => $action,
                    'description' => 'Authorized server file operation: ' . $action,
                    'inputSchema' => [
                        'type' => 'object',
                        'properties' => (object)$properties,
                        'required' => bridge_manifest_required_arguments($action),
                        'additionalProperties' => false,
                    ],
                ];
            }
            continue;
        }
        $tools[] = ['name'=>$action,'description'=>'Bridge action: '.$action.'. OAuth and server authorization required. Arguments follow the Bridge API; instance permissions apply.', 'inputSchema'=>['type'=>'object','properties'=>(object)[],'additionalProperties'=>true]];
    }
    return $tools;
}
function bridge_core_instance(string $root): ?array {
    $i = json_decode(@file_get_contents($root.'/var/config/instance.json') ?: '',true);
    if (!is_array($i) || ($i['schema_version'] ?? null)!==4 || !is_string($i['application_root'] ?? null) || realpath($i['application_root'])!==realpath($root) || !is_array($i['permissions'] ?? null)) return null;
    return $i;
}
function bridge_core_mcp_call(string $root,string $name,array $args=[],?array $identity=null): array {
    if (in_array($name,['bridge_info','private_ping','oauth_status'],true)) {
        if ($args !== []) return ['error'=>'Tool accepts no arguments'];
        return match($name) {
            'bridge_info'=>['text'=>bridge_core_public_info()],
            'private_ping'=>['text'=>json_encode(['private'=>true,'message'=>'Authorized'])],
            'oauth_status'=>['text'=>'OAuth authentication verified'],
        };
    }
    if (!in_array($name,bridge_core_actions(),true)) return ['error'=>'Unknown tool'];
    $i=bridge_core_instance($root);
    if (!$i || !bridge_core_allowed($i,$name)) return ['error'=>'Action not authorized'];
    if (bridge_manifest_managed($name)) {
        $r = bridge_manifest_execute($root, $name, $args, 'mcp', $i, $identity);
        return ['text'=>json_encode($r,JSON_UNESCAPED_SLASHES|JSON_INVALID_UTF8_SUBSTITUTE),'isError'=>($r['ok']??false)!==true];
    }
    // DEV-only restricted test entrypoint; no generic shell or legacy action gate.
    // The worker owns the actual allowlisted test commands and validates the commit.
    if ($name === 'test' && ($i['environment'] ?? null) === 'dev') {
        if (array_key_exists('action', $args)) return ['error'=>'Action is selected by tool name'];
        if (isset($args['environment']) && $args['environment'] !== 'dev') return ['error'=>'Environment mismatch'];
        $suite = $args['suite'] ?? 'internal';
        if (!bridge_core_dev_test_suite_allowed($suite, is_string($args['project'] ?? null) ? $args['project'] : null)) return ['error'=>'Only approved DEV test suites are enabled through OAuth'];
        if ($suite === 'acceptance') {
            if (array_diff(array_keys($args), ['project','environment','suite','playbook','dry_run'])) return ['error'=>'Unsupported acceptance argument'];
            if (($args['project'] ?? null) !== 'blacksheep-bridge') return ['error'=>'Acceptance limited to Bridge DEV'];
            if (($args['playbook'] ?? 'acceptance') !== 'acceptance') return ['error'=>'Only the reviewed acceptance playbook is permitted'];
            if (!is_bool($args['dry_run'] ?? false)) return ['error'=>'dry_run must be boolean'];
            $r = bridge_core_dispatch($root, ['action'=>'test','environment'=>'dev','project'=>'blacksheep-bridge',
                'suite'=>'acceptance','playbook'=>'acceptance','dry_run'=>($args['dry_run'] ?? false)]);
            return ['text'=>'Bridge test result:\\n'.json_encode($r,JSON_UNESCAPED_SLASHES|JSON_INVALID_UTF8_SUBSTITUTE),
                'isError'=>($r['ok']??false)!==true];
        }
        if (array_diff(array_keys($args), ['project','environment','suite','commit'])) return ['error'=>'Unsupported test argument'];
        if (!isset($args['project']) || !is_string($args['project']) ||
            !preg_match('/^[a-z][a-z0-9-]{1,63}$/D', $args['project'])) return ['error'=>'Registered project required'];
        if (!isset($args['commit']) || !is_string($args['commit']) ||
            !preg_match('/^[a-f0-9]{40}$/D', $args['commit'])) return ['error'=>'Full commit SHA required'];
        $r = bridge_core_dispatch($root, ['action'=>'test','environment'=>'dev',
            'project'=>$args['project'],'suite'=>$suite,'commit'=>$args['commit']]);
        return ['text'=>'Bridge test result:\n'.json_encode($r,JSON_UNESCAPED_SLASHES|JSON_INVALID_UTF8_SUBSTITUTE),
            'isError'=>($r['ok']??false)!==true];
    }
    // DEV-only read-only status lookup for existing test jobs.
    if ($name === 'status' && ($i['environment'] ?? null) === 'dev') {
        if (array_diff(array_keys($args), ['environment','project','job_id'])) return ['error'=>'Unsupported status argument'];
        if (isset($args['environment']) && $args['environment'] !== 'dev') return ['error'=>'Environment mismatch'];
        if (!isset($args['project']) || !is_string($args['project']) ||
            !preg_match('/^[a-z][a-z0-9-]{1,63}$/D', $args['project'])) return ['error'=>'Registered project required'];
        if (isset($args['job_id']) && (!is_string($args['job_id']) ||
            !preg_match('/^[a-f0-9]{32}$/D', $args['job_id']))) return ['error'=>'Invalid test job ID'];
        $request = ['action'=>'status','environment'=>'dev','project'=>$args['project']];
        if (isset($args['job_id'])) $request['job_id'] = $args['job_id'];
        $r = bridge_core_dispatch($root, $request);
        return ['text'=>'Bridge test status result:\n'.json_encode($r,JSON_UNESCAPED_SLASHES|JSON_INVALID_UTF8_SUBSTITUTE),
            'isError'=>($r['ok']??false)!==true];
    }
    // Unmigrated tools retain their existing execution gate.
    if (!bridge_oauth_execution_allowed($i, $name, $identity)) return ['error'=>'OAuth Bridge execution not enabled'];
    if (array_key_exists('action',$args)) return ['error'=>'Action is selected by tool name'];
    if (isset($args['environment']) && $args['environment']!==($i['environment']??null)) return ['error'=>'Environment mismatch'];
    $r=bridge_core_dispatch($root,['action'=>$name]+$args);
    return ['text'=>json_encode($r,JSON_UNESCAPED_SLASHES|JSON_INVALID_UTF8_SUBSTITUTE),'isError'=>($r['ok']??false)!==true];
}
