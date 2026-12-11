<?php
// Echo-only prototype: no credentials, file access or command execution.
header('Content-Type: application/json; charset=utf-8');
header('Cache-Control: no-store');
function fail_bridge($status, $message) {
    http_response_code($status);
    echo json_encode(array('ok' => false, 'error' => $message));
    exit;
}
if ($_SERVER['REQUEST_METHOD'] !== 'POST') {
    header('Allow: POST');
    fail_bridge(405, 'Send a POST request with a JSON message');
}
$raw = file_get_contents('php://input', false, null, 0, 8193);
if ($raw === false || strlen($raw) > 8192) {
    fail_bridge(413, 'Request too large');
}
$data = json_decode($raw, true);
if (!is_array($data) || !isset($data['message']) || !is_string($data['message']) || strlen($data['message']) > 1000) {
    fail_bridge(400, 'Provide a message string of at most 1000 bytes');
}
$request = json_encode(array('operation' => 'echo', 'message' => $data['message'])) . "\n";
$socket = @stream_socket_client('unix:///run/blacksheep-bridge/bridge.sock', $errno, $errstr, 3);
if (!$socket) {
    fail_bridge(503, 'Echo service unavailable');
}
stream_set_timeout($socket, 5);
$offset = 0;
while ($offset < strlen($request)) {
    $written = fwrite($socket, substr($request, $offset));
    if ($written === false || $written === 0) {
        fclose($socket);
        fail_bridge(502, 'Could not send request to echo service');
    }
    $offset += $written;
}
$response = fgets($socket, 16384);
fclose($socket);
if ($response === false || substr($response, -1) !== "\n" || !is_array(json_decode($response, true))) {
    fail_bridge(502, 'Invalid response from echo service');
}
echo $response;
