<?php
// Echo-only prototype extended with authenticated fixed diagnostic commands.
header('Cache-Control: no-store');
$bridgeView = isset($_GET['view']) ? $_GET['view'] : 'json';
unset($_GET['view']);
$bridgeRoot = dirname(__DIR__);
require_once $bridgeRoot . '/lib/bridge_core.php';
$instance = json_decode(@file_get_contents($bridgeRoot . '/var/config/instance.json'), true);
if (!is_array($instance) || !isset($instance['schema_version'], $instance['application_root'], $instance['environment'], $instance['api_url'], $instance['secrets_root'], $instance['permissions'], $instance['profile']) || $instance['schema_version'] !== 4 || realpath($instance['application_root']) !== realpath($bridgeRoot)) {
    header('Content-Type: application/json; charset=utf-8');
    http_response_code(503);
    echo json_encode(array('ok' => false, 'error' => 'Instance configuration unavailable; bootstrap this installation'));
    exit;
}
$bridgeEnvironment = $instance['environment'];
$bridgeUrl = parse_url($instance['api_url'], PHP_URL_PATH) ?: '/';
$secretsRoot = rtrim($instance['secrets_root'], '/');
$trace = array(array('file' => 'public/index.php', 'step' => 'php_reached', 'ok' => true));
function bridge_respond($response) {
    global $bridgeView, $trace, $bridgeUrl, $bridgeActions, $bridgeManifest, $instance;
    if (isset($response['requests'][2]['parameters'])) {
        if (!in_array('clone_repository', $bridgeActions, true)) unset($response['requests'][2]['parameters']['clone_repository']);
        if (!in_array('create_repository', $bridgeActions, true)) unset($response['requests'][2]['parameters']['create_repository']);
        if (!in_array('test', $bridgeActions, true)) unset($response['requests'][2]['parameters']['test']);
        if (!in_array('diff', $bridgeActions, true)) unset($response['requests'][2]['parameters']['git']);
        // The group contains only available actions, even if read is unavailable.
        // Managed actions use the manifest definition below, not nested legacy examples.
        if (isset($response['requests'][2]['parameters']['files']['actions'])) {
            $fileActions = $response['requests'][2]['parameters']['files']['actions'];
            foreach ($fileActions as $i => $action) {
                if (!in_array($action, $bridgeActions, true)) unset($fileActions[$i]);
                if (bridge_manifest_managed($action) || !in_array($action, $bridgeActions, true)) {
                    unset($response['requests'][2]['parameters']['files'][$action]);
                }
            }
            if ($fileActions) $response['requests'][2]['parameters']['files']['actions'] = array_values($fileActions);
            else unset($response['requests'][2]['parameters']['files']);
        }
        // Replace legacy definitions for managed tools and add newly migrated definitions.
        $managedCandidates = array_keys(bridge_manifest_handler_arguments());
        foreach ($managedCandidates as $action) {
            if (!bridge_manifest_managed($action)) continue;
            if (isset($bridgeManifest[$action]) && in_array($action, $bridgeActions, true)) {
                $definition = $bridgeManifest[$action];
                $response['requests'][2]['parameters'][$action] = [
                    'action'=>$action, 'description'=>$definition['description'], 'inputSchema'=>$definition['inputSchema']
                ];
            } else {
                unset($response['requests'][2]['parameters'][$action]);
            }
        }
    }
    if (isset($response['requests'][2]['project_selection']) && !in_array('projects', $bridgeActions, true)) {
        unset($response['requests'][2]['project_selection']['discovery']);
        $response['requests'][2]['project_selection']['description'] = 'Project discovery is unavailable in this instance. Secrets is not a project.';
    }
    if (isset($response['requests']) && empty($instance['allow_diagnostic_commands'])) {
        unset($response['requests'][1]);
        $response['requests'] = array_values($response['requests']);
    }
    $response['trace'] = $trace;
    $responseJson = json_encode($response, JSON_PRETTY_PRINT | JSON_UNESCAPED_SLASHES);
    if ($bridgeView === 'html') {
        header('Content-Type: text/html; charset=utf-8');
        require dirname(__DIR__) . '/templates/response.php';
    } else {
        header('Content-Type: application/json; charset=utf-8');
        echo $responseJson;
    }
}
if (!is_string($bridgeView) || !in_array($bridgeView, array('json', 'html'), true)) {
    $bridgeView = 'json';
    http_response_code(400);
    bridge_respond(array('ok' => false, 'error' => 'Use view=json or view=html'));
    exit;
}

// The same operation lists drive discovery and request validation.
$allowHttpDeployment = !empty($instance['allow_http_deployment']);
$bridgeTests = array('php', 'socket', 'chain', 'ping', 'status', 'echo');
$bridgeActions = isset($instance['permissions']) && is_array($instance['permissions']) ? $instance['permissions'] : array();
$bridgeManifest = [];
try {
    $bridgeManifest = bridge_manifest_tools($bridgeRoot);
} catch (RuntimeException $e) {
    // Fail closed for managed tools; unrelated legacy actions remain available.
}
foreach ($bridgeActions as $i => $action) {
    if (!is_string($action) || !bridge_manifest_managed($action)) continue;
    $definition = $bridgeManifest[$action] ?? null;
    if (!$definition || !$definition['x-bridge']['enabled'] || !in_array('rest', $definition['x-bridge']['transports'], true)) {
        unset($bridgeActions[$i]);
    }
}
$bridgeActions = array_values($bridgeActions);
$bridgeCommands = array('pwd', 'whoami', 'uname -s', 'python3 --version');
if ($_SERVER['REQUEST_METHOD'] === 'GET' && count($_GET) === 0) {
    header('Content-Type: application/json; charset=utf-8');
    bridge_respond(array(
        'ok' => true, 'api' => 'Blacksheep Bridge', 'version' => '1.5',
        'trace_scope' => 'Observed request steps only; job.trace records asynchronous execution. This is not a dry run or a complete dependency inventory.',
        'environment' => $bridgeEnvironment,
        'deployment_endpoint' => $instance['api_url'],
        'description' => 'Discover supported requests here. Supply credentials only in the documented headers.',
        'links' => array('self' => $bridgeUrl, 'html' => $bridgeUrl . '?view=html'),
        'authentication' => array('type' => 'shared_token', 'diagnostic_header' => 'X-Bridge-Token',
            'deployment_header' => 'X-Bridge-Deploy-Token', 'same_token' => true),
        'transport' => array('https_required_for_deployment' => !$allowHttpDeployment,
            'http_deployment' => $allowHttpDeployment ? 'temporarily_enabled' : 'disabled'),
        'diagnostics' => array('method' => 'GET', 'authentication_required' => false,
            'parameter' => 'test', 'allowed_values' => $bridgeTests,
            'example' => $bridgeUrl . '?test=chain', 'message' => 'Optional string, at most 1000 bytes for echo/chain/status/ping'),
        'requests' => array(
            array('method' => 'POST', 'content_type' => 'application/json', 'header' => 'X-Bridge-Token',
                'operation' => 'echo', 'required' => array('message' => 'String, at most 1000 bytes'),
                'example' => array('operation' => 'echo', 'message' => 'Hello')),
            array('method' => 'POST', 'content_type' => 'application/json', 'header' => 'X-Bridge-Token',
                'operation' => 'command', 'required' => array('command' => $bridgeCommands),
                'example' => array('operation' => 'command', 'command' => 'whoami')),
            array('method' => 'POST', 'content_type' => 'application/json', 'header' => 'X-Bridge-Deploy-Token',
                'actions' => $bridgeActions,
                'environment' => $bridgeEnvironment,
                'profile' => $instance['profile'],
                'limits' => array('file_bytes' => 524288, 'request_bytes' => 786432),
                'environment_required' => false,
                'project_selection' => array('parameter' => 'project', 'default' => 'blacksheep-bridge',
                    'discovery' => array('action' => 'projects'),
                    'description' => 'Authenticate and request projects for current registered names, branches and supported actions. Secrets is not a project.'),
                'parameters' => bridge_core_parameters($bridgeEnvironment),
                'workflow' => array('Submit local pull; poll until succeeded',
                    'Authoring profile: test exact commit, then install. Deployment profile: install tests Bridge internally.',
                    'Poll status until succeeded'),
                'job_states' => array('queued', 'running', 'succeeded', 'failed', 'interrupted'))
        ),
        'errors' => array('400' => 'Invalid request', '401' => 'Missing or invalid token',
            '403' => 'HTTPS required when HTTP deployment disabled', '405' => 'Unsupported method',
            '413' => 'Request too large', '422' => 'Deployment worker rejected request',
            '502' => 'Invalid backend response', '503' => 'Backend or token configuration unavailable'),
        'next' => 'Use only advertised actions. File and Git authoring is available in the authoring profile; deployment profile allows cloning existing repositories, pull/install and job status. Poll asynchronous jobs. After the initial bootstrap, install jobs refresh changed worker code through an independent updater; poll the same job ID across the restart.'
    ));
    exit;
}
header('Content-Type: application/json; charset=utf-8');
function trace_bridge($step) {
    global $trace;
    $trace[] = array('file' => 'public/index.php', 'step' => $step, 'ok' => true);
}
function fail_bridge($status, $message) {
    global $trace;
    http_response_code($status);
    bridge_respond(array('ok' => false, 'error' => $message, 'trace' => $trace));
    exit;
}
// Deployment uses its own header and an independent worker, with the same shared token.
// Temporary development setting requested by the server owner. Set false once HTTPS is configured.
// HTTP exposes the deployment token in transit; token authentication remains required below.
if ($_SERVER['REQUEST_METHOD'] === 'POST' && isset($_SERVER['HTTP_X_BRIDGE_DEPLOY_TOKEN'])) {
    if (!$allowHttpDeployment && (empty($_SERVER['HTTPS']) || $_SERVER['HTTPS'] === 'off')) {
        fail_bridge(403, 'Deployment requests require HTTPS');
    }
    $expectedDeploy = @file_get_contents($secretsRoot . '/blacksheep-bridge/token');
    $providedDeploy = $_SERVER['HTTP_X_BRIDGE_DEPLOY_TOKEN'];
    if ($expectedDeploy === false || trim($expectedDeploy) === '' || !hash_equals(trim($expectedDeploy), $providedDeploy)) {
        fail_bridge(401, 'Invalid deployment token');
    }
    trace_bridge('deployment_token_validated');
    $rawDeploy = file_get_contents('php://input', false, null, 0, 786433);
    if ($rawDeploy === false || strlen($rawDeploy) > 786432) fail_bridge(413, 'Request too large');
    $deploy = json_decode($rawDeploy, true);
    if (!is_array($deploy) || !isset($deploy['action']) || !is_string($deploy['action']) || !bridge_core_allowed($instance, $deploy['action'])) {
        fail_bridge(400, 'Action is unavailable in this instance; consult discovery actions');
    }
    if (bridge_manifest_managed($deploy['action'])) {
        $args = $deploy;
        unset($args['action']);
        // This principal is constructed only after validating the protected deployment token.
        $result = bridge_manifest_execute($bridgeRoot, $deploy['action'], $args, 'rest', $instance, ['deployment_token_validated'=>true]);
    } else {
        $result = bridge_core_dispatch($bridgeRoot, $deploy);
    }
    if (isset($result['_http'])) {
        $status = $result['_http'];
        unset($result['_http']);
        fail_bridge($status, $result['error']);
    }
    trace_bridge('deployment_response_received');
    if (isset($result['trace']) && is_array($result['trace'])) $trace = array_merge($trace, $result['trace']);
    trace_bridge('deployment_response_received');
    if (isset($result['ok']) && $result['ok'] === false) http_response_code(422);
    bridge_respond($result);
    exit;
}

$diagnostic = $_SERVER['REQUEST_METHOD'] === 'GET';
if ($diagnostic) {
    $test = isset($_GET['test']) ? $_GET['test'] : 'chain';
    if (!is_string($test) || !in_array($test, $bridgeTests, true)) {
        fail_bridge(400, 'Unknown test. Use php, socket, chain, ping, status or echo');
    }
    trace_bridge('request_validated');
    if ($test === 'php') {
        bridge_respond(array('ok' => true, 'service' => 'blacksheep-bridge-php', 'scope' => 'PHP only; Python not tested', 'trace' => $trace));
        exit;
    }
    $data = array('message' => isset($_GET['message']) ? $_GET['message'] : 'Bridge health check');
} elseif ($_SERVER['REQUEST_METHOD'] === 'POST') {
    $expected = @file_get_contents($secretsRoot . '/blacksheep-bridge/token');
    if ($expected === false || trim($expected) === '') {
        fail_bridge(503, 'Bridge token is not configured');
    }
    $provided = isset($_SERVER['HTTP_X_BRIDGE_TOKEN']) ? $_SERVER['HTTP_X_BRIDGE_TOKEN'] : '';
    if (!is_string($provided) || !hash_equals(trim($expected), $provided)) {
        fail_bridge(401, 'Missing or invalid bridge token');
    }
    trace_bridge('token_validated');
    $raw = file_get_contents('php://input', false, null, 0, 8193);
    if ($raw === false || strlen($raw) > 8192) {
        fail_bridge(413, 'Request too large');
    }
    $data = json_decode($raw, true);
} else {
    header('Allow: GET, POST');
    fail_bridge(405, 'Use GET for diagnostics or POST with a JSON message');
}
if (!is_array($data)) {
    fail_bridge(400, 'Provide a JSON object');
}
$operation = isset($data['operation']) ? $data['operation'] : 'echo';
if ($diagnostic || $operation === 'echo') {
    if (!isset($data['message']) || !is_string($data['message']) || strlen($data['message']) > 1000) {
        fail_bridge(400, 'Provide a message string of at most 1000 bytes');
    }
    $payload = array('operation' => 'echo', 'message' => $data['message']);
} elseif ($operation === 'command') {
    if (empty($instance['allow_diagnostic_commands'])) fail_bridge(403, 'Diagnostic commands are disabled for this instance');
    if (!isset($data['command']) || !is_string($data['command']) || strlen($data['command']) > 1000 || !in_array($data['command'], $bridgeCommands, true)) {
        fail_bridge(400, 'Provide a command string of at most 1000 bytes');
    }
    $payload = array('operation' => 'command', 'command' => $data['command']);
} else {
    fail_bridge(400, 'Unknown operation');
}
$encoded = json_encode($payload);
if ($encoded === false) fail_bridge(400, 'Invalid text encoding');
$request = $encoded . "\n";
trace_bridge('message_validated');
$socket = @stream_socket_client('unix://' . $bridgeRoot . '/var/run/diagnostic/bridge.sock', $errno, $errstr, 3);
if (!$socket) {
    fail_bridge(503, 'Echo service unavailable');
}
stream_set_timeout($socket, 5);
trace_bridge('python_socket_connected');
if ($diagnostic && $test === 'socket') {
    fclose($socket);
    bridge_respond(array('ok' => true, 'scope' => 'Socket connectivity only; Python response not tested', 'trace' => $trace));
    exit;
}
$offset = 0;
while ($offset < strlen($request)) {
    $written = fwrite($socket, substr($request, $offset));
    if ($written === false || $written === 0) {
        fclose($socket);
        fail_bridge(502, 'Could not send request to echo service');
    }
    $offset += $written;
}
trace_bridge('request_sent_to_python');
$response = fgets($socket, 16384);
fclose($socket);
if ($response === false || substr($response, -1) !== "\n" || !is_array(json_decode($response, true))) {
    fail_bridge(502, 'Invalid response from echo service');
}
$reply = json_decode($response, true);
if (isset($reply['trace']) && is_array($reply['trace'])) $trace = array_merge($trace, $reply['trace']);
trace_bridge('python_response_received');
if ($diagnostic) {
    if (!isset($reply['ok'], $reply['service'], $reply['message']) || $reply['ok'] !== true || $reply['service'] !== 'blacksheep-bridge-python' || $reply['message'] !== $data['message']) {
        fail_bridge(502, 'Python echo verification failed');
    }
    trace_bridge('python_echo_verified');
    $reply['trace'] = $trace;
    bridge_respond($reply);
    exit;
}
if (isset($reply['ok']) && $reply['ok'] === false) http_response_code(422);
$reply['trace'] = $trace;
bridge_respond($reply);
