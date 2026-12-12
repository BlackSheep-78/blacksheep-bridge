<?php
// Echo-only prototype extended with authenticated fixed diagnostic commands.
header('Cache-Control: no-store');
if ($_SERVER['REQUEST_METHOD'] === 'GET' && count($_GET) === 0) {
    header('Content-Type: text/html; charset=utf-8');
    echo <<<'HTML'
<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Blacksheep Bridge Diagnostics</title>
<style>body{font:18px system-ui;max-width:760px;margin:40px auto;padding:0 20px;background:#10202c;color:#eef6fa}a{color:#65dfce}li{margin:20px 0}small{color:#b9c9d3}</style></head>
<body><h1>Bridge diagnostics</h1><p>Choose a read-only test. Each response lists the completed steps; an error identifies where the test stopped.</p>
<ul><li><a href="?test=php">Test PHP only</a><br><small>Confirms this PHP page executes. Does not contact Python.</small></li>
<li><a href="?test=socket">Test Python socket connectivity</a><br><small>Checks whether PHP can connect to the service socket. Does not verify Python's response.</small></li>
<li><a href="?test=chain">Test the full chain</a><br><small>PHP → socket → Python → response → verified echo.</small></li>
<li><a href="?test=echo&amp;message=Hello%20George">Echo “Hello George” through Python</a></li>
<li><a href="?test=status">Check service health</a><br><small>Runs a complete echo round trip, rather than only checking whether a socket exists.</small></li></ul>
<p><small>These tests do not execute commands or change settings. Existing JSON POST requests remain supported.</small></p>
<form id="command-form"><h2>Authenticated POST test</h2>
<label>Test token <input id="token" type="password" autocomplete="off" required></label>
<label>Command <select id="command"><option>pwd</option><option>whoami</option><option>uname -s</option><option>python3 --version</option></select></label>
<button type="submit">Run diagnostic command</button>
<p><small>Token sent in X-Bridge-Token. HTTP test only: the token is not encrypted in transit. Commands are restricted to this list.</small></p></form>
<section aria-live="polite" aria-busy="false" id="results"><h2>Test result</h2><p id="summary">Choose a test above.</p><ol id="steps"></ol><pre id="details" style="white-space:pre-wrap;overflow-wrap:anywhere"></pre></section>
<script>
const results = document.getElementById('results');
const summary = document.getElementById('summary');
const steps = document.getElementById('steps');
const details = document.getElementById('details');
let running = false;
document.getElementById('command-form').addEventListener('submit', event => {
  event.preventDefault();
  runTest('Command: ' + document.getElementById('command').value, window.location.pathname, {
    method: 'POST',
    headers: {'Content-Type': 'application/json', 'X-Bridge-Token': document.getElementById('token').value},
    body: JSON.stringify({operation: 'command', command: document.getElementById('command').value})
  });
});
document.querySelectorAll('a[href^="?test="]').forEach(link => {
  link.addEventListener('click', event => {
    event.preventDefault();
    runTest(link.textContent, link.getAttribute('href'), {});
  });
});
async function runTest(label, url, options) {
    if (running) return;
    running = true;
    results.setAttribute('aria-busy', 'true');
    summary.textContent = 'Running: ' + label;
    steps.replaceChildren();
    details.textContent = '';
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 15000);
    try {
      const response = await fetch(url, {...options, cache: 'no-store', signal: controller.signal});
      const data = await response.json();
      summary.textContent = response.ok && data.ok === true ? 'Passed: ' + label : 'Failed: ' + (data.error || 'HTTP ' + response.status);
      if (Array.isArray(data.trace)) data.trace.forEach(step => {
        const item = document.createElement('li');
        item.textContent = (step.ok ? 'Passed: ' : 'Failed: ') + step.step.replaceAll('_', ' ');
        steps.appendChild(item);
      });
      details.textContent = JSON.stringify(data, null, 2);
    } catch (error) {
      summary.textContent = error.name === 'AbortError' ? 'Test timed out. The menu is ready to try again.' : 'Could not read the test response: ' + error.message;
    } finally {
      clearTimeout(timeout);
      results.setAttribute('aria-busy', 'false');
      running = false;
    }
}
</script></body></html>
HTML;
    exit;
}
header('Content-Type: application/json; charset=utf-8');
$trace = array(array('step' => 'php_reached', 'ok' => true));
function trace_bridge($step) {
    global $trace;
    $trace[] = array('step' => $step, 'ok' => true);
}
function fail_bridge($status, $message) {
    global $trace;
    http_response_code($status);
    echo json_encode(array('ok' => false, 'error' => $message, 'trace' => $trace), JSON_PRETTY_PRINT);
    exit;
}
// Deployment requests use a separate token and independent worker so installs can restart this bridge.
// Temporary development setting requested by the server owner. Set false once HTTPS is configured.
// HTTP exposes the deployment token in transit; token authentication remains required below.
const ALLOW_HTTP_DEPLOYMENT = true;
if ($_SERVER['REQUEST_METHOD'] === 'POST' && isset($_SERVER['HTTP_X_BRIDGE_DEPLOY_TOKEN'])) {
    if (!ALLOW_HTTP_DEPLOYMENT && (empty($_SERVER['HTTPS']) || $_SERVER['HTTPS'] === 'off')) {
        fail_bridge(403, 'Deployment requests require HTTPS');
    }
    $expectedDeploy = @file_get_contents('/etc/blacksheep-bridge/deploy-token');
    $providedDeploy = $_SERVER['HTTP_X_BRIDGE_DEPLOY_TOKEN'];
    if ($expectedDeploy === false || trim($expectedDeploy) === '' || !hash_equals(trim($expectedDeploy), $providedDeploy)) {
        fail_bridge(401, 'Invalid deployment token');
    }
    $rawDeploy = file_get_contents('php://input', false, null, 0, 4097);
    if ($rawDeploy === false || strlen($rawDeploy) > 4096) fail_bridge(413, 'Request too large');
    $deploy = json_decode($rawDeploy, true);
    if (!is_array($deploy) || !isset($deploy['action']) || !in_array($deploy['action'], array('pull', 'install', 'status'), true)) {
        fail_bridge(400, 'Use pull, install or status');
    }
    $worker = @stream_socket_client('unix:///run/blacksheep-deploy/deploy.sock', $errno, $errstr, 3);
    if (!$worker) fail_bridge(503, 'Deployment manager unavailable');
    stream_set_timeout($worker, 5);
    $wire = json_encode($deploy) . "\n";
    $offset = 0;
    while ($offset < strlen($wire)) {
        $n = fwrite($worker, substr($wire, $offset));
        if ($n === false || $n === 0) fail_bridge(502, 'Deployment request failed');
        $offset += $n;
    }
    $response = fgets($worker, 16384);
    fclose($worker);
    $result = $response === false ? null : json_decode($response, true);
    if (!is_array($result)) fail_bridge(502, 'Invalid deployment response');
    if (isset($result['ok']) && $result['ok'] === false) http_response_code(422);
    echo json_encode($result, JSON_PRETTY_PRINT);
    exit;
}

$diagnostic = $_SERVER['REQUEST_METHOD'] === 'GET';
if ($diagnostic) {
    $test = isset($_GET['test']) ? $_GET['test'] : 'chain';
    if (!is_string($test) || !in_array($test, array('php', 'socket', 'chain', 'ping', 'status', 'echo'), true)) {
        fail_bridge(400, 'Unknown test. Use php, socket, chain, ping, status or echo');
    }
    trace_bridge('request_validated');
    if ($test === 'php') {
        echo json_encode(array('ok' => true, 'service' => 'blacksheep-bridge-php', 'scope' => 'PHP only; Python not tested', 'trace' => $trace), JSON_PRETTY_PRINT);
        exit;
    }
    $data = array('message' => isset($_GET['message']) ? $_GET['message'] : 'Bridge health check');
} elseif ($_SERVER['REQUEST_METHOD'] === 'POST') {
    $expected = @file_get_contents('/etc/blacksheep-bridge/deploy-token');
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
    if (!isset($data['command']) || !is_string($data['command']) || strlen($data['command']) > 1000) {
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
$socket = @stream_socket_client('unix:///run/blacksheep-bridge/bridge.sock', $errno, $errstr, 3);
if (!$socket) {
    fail_bridge(503, 'Echo service unavailable');
}
stream_set_timeout($socket, 5);
trace_bridge('python_socket_connected');
if ($diagnostic && $test === 'socket') {
    fclose($socket);
    echo json_encode(array('ok' => true, 'scope' => 'Socket connectivity only; Python response not tested', 'trace' => $trace), JSON_PRETTY_PRINT);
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
trace_bridge('python_response_received');
$reply = json_decode($response, true);
if ($diagnostic) {
    if (!isset($reply['ok'], $reply['service'], $reply['message']) || $reply['ok'] !== true || $reply['service'] !== 'blacksheep-bridge-python' || $reply['message'] !== $data['message']) {
        fail_bridge(502, 'Python echo verification failed');
    }
    trace_bridge('python_echo_verified');
    $reply['trace'] = $trace;
    echo json_encode($reply, JSON_PRETTY_PRINT);
    exit;
}
if (isset($reply['ok']) && $reply['ok'] === false) http_response_code(422);
$reply['trace'] = $trace;
echo json_encode($reply, JSON_PRETTY_PRINT);
