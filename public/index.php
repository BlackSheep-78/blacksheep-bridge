<?php
// Echo-only prototype extended with authenticated fixed diagnostic commands.
header('Cache-Control: no-store');
$bridgeView = isset($_GET['view']) ? $_GET['view'] : 'json';
unset($_GET['view']);
$bridgeRoot = dirname(__DIR__);
$instance = json_decode(@file_get_contents($bridgeRoot . '/var/config/instance.json'), true);
if (!is_array($instance) || !isset($instance['schema_version'], $instance['application_root'], $instance['environment'], $instance['api_url'], $instance['secrets_root']) || $instance['schema_version'] !== 3 || realpath($instance['application_root']) !== realpath($bridgeRoot)) {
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
    global $bridgeView, $trace, $bridgeUrl;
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
$bridgeActions = array('pull', 'test', 'install', 'status', 'projects');
$bridgeCommands = array('pwd', 'whoami', 'uname -s', 'python3 --version');
if ($_SERVER['REQUEST_METHOD'] === 'GET' && count($_GET) === 0) {
    header('Content-Type: application/json; charset=utf-8');
    bridge_respond(array(
        'ok' => true, 'api' => 'Blacksheep Bridge', 'version' => '1.4',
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
                'environments' => array('pull' => $bridgeEnvironment, 'test' => $bridgeEnvironment, 'install' => $bridgeEnvironment),
                'environment_required' => false,
                'project_selection' => array('parameter' => 'project', 'default' => 'blacksheep-bridge',
                    'discovery' => array('action' => 'projects'),
                    'description' => 'Authenticate and request projects for current registered names, branches and supported actions. Secrets is not a project.'),
                'parameters' => array('projects' => array('action' => 'projects'),
                    'pull' => array('action' => 'pull', 'environment' => $bridgeEnvironment, 'project' => 'Registered name returned by projects'),
                    'test' => array('action' => 'test', 'environment' => $bridgeEnvironment, 'commit' => 'Full commit hash from this instance pull'),
                    'install' => array('action' => 'install', 'environment' => $bridgeEnvironment, 'project' => 'blacksheep-bridge only, within this instance', 'commit' => 'Required: full 40-character commit hash from successful pull'),
                    'status' => array('action' => 'status', 'project' => 'Same project used to submit the job', 'job_id' => 'Required: 32-character job ID from pull/install')),
                'workflow' => array('Submit local pull; poll until succeeded', 'Submit local test for that commit; poll until succeeded',
                    'Submit local install for the tested commit; receive job_id', 'Poll status until succeeded and health_check is passed'),
                'job_states' => array('queued', 'running', 'succeeded', 'failed', 'interrupted'))
        ),
        'errors' => array('400' => 'Invalid request', '401' => 'Missing or invalid token',
            '403' => 'HTTPS required when HTTP deployment disabled', '405' => 'Unsupported method',
            '413' => 'Request too large', '422' => 'Deployment worker rejected request',
            '502' => 'Invalid backend response', '503' => 'Backend or token configuration unavailable'),
        'next' => 'Pull, test and install within this instance only. Poll each job. Worker updates require manual bootstrap of this instance.'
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
    $rawDeploy = file_get_contents('php://input', false, null, 0, 4097);
    if ($rawDeploy === false || strlen($rawDeploy) > 4096) fail_bridge(413, 'Request too large');
    $deploy = json_decode($rawDeploy, true);
    if (!is_array($deploy) || !isset($deploy['action']) || !in_array($deploy['action'], $bridgeActions, true)) {
        fail_bridge(400, 'Use projects, pull, test, install or status');
    }
    $worker = @stream_socket_client('unix://' . $bridgeRoot . '/var/run/deploy/deploy.sock', $errno, $errstr, 3);
    if (!$worker) fail_bridge(503, 'Deployment manager unavailable');
    trace_bridge('deployment_socket_connected');
    stream_set_timeout($worker, 5);
    $wire = json_encode($deploy) . "\n";
    $offset = 0;
    while ($offset < strlen($wire)) {
        $n = fwrite($worker, substr($wire, $offset));
        if ($n === false || $n === 0) fail_bridge(502, 'Deployment request failed');
        $offset += $n;
    }
    trace_bridge('request_sent_to_deployment_worker');
    $response = fgets($worker, 65536);
    fclose($worker);
    $result = $response === false ? null : json_decode($response, true);
    if (!is_array($result)) fail_bridge(502, 'Invalid deployment response');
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
