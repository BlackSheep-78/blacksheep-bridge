<?php
/** Minimal stateless MCP Streamable HTTP endpoint. Authentication and protocol adapter for shared Bridge core. */
require_once dirname(__DIR__) . '/lib/bridge_core.php';
require_once dirname(__DIR__) . '/lib/oauth_guard.php';
header('Cache-Control: no-store');
header('Content-Type: application/json; charset=utf-8');
header('X-Content-Type-Options: nosniff');
function mcp_error($id, $code, $message, $http = 200) {
    http_response_code($http);
    echo json_encode(['jsonrpc'=>'2.0','id'=>$id,'error'=>['code'=>$code,'message'=>$message]], JSON_UNESCAPED_SLASHES);
    exit;
}
$method = $_SERVER['REQUEST_METHOD'] ?? '';
if ($method !== 'POST') {
    header('Allow: POST');
    mcp_error(null, -32600, 'POST required', 405);
}
if (stripos($_SERVER['CONTENT_TYPE'] ?? '', 'application/json') !== 0) {
    mcp_error(null, -32600, 'Content-Type must be application/json', 415);
}
$raw = file_get_contents('php://input', false, null, 0, 65537);
if ($raw === false || strlen($raw) > 65536) mcp_error(null, -32600, 'Request too large', 413);
$request = json_decode($raw, true);
if (!is_array($request) || array_is_list($request) || ($request['jsonrpc'] ?? null) !== '2.0' || !is_string($request['method'] ?? null)) {
    mcp_error(null, -32600, 'Invalid JSON-RPC request', 400);
}
$id = $request['id'] ?? null;
if (!array_key_exists('id', $request)) {
    // MCP notifications are one-way and must not receive JSON-RPC responses.
    http_response_code(202);
    exit;
}
if (!is_int($id) && !is_string($id)) mcp_error(null, -32600, 'Invalid request id', 400);
$params = $request['params'] ?? [];
if (!is_array($params)) mcp_error($id, -32602, 'Invalid params');
$protocol = '2025-03-26';
switch ($request['method']) {
    case 'initialize':
        $result = ['protocolVersion'=>$protocol, 'capabilities'=>['tools'=>['listChanged'=>false]],
            'serverInfo'=>['name'=>'blacksheep-bridge-mcp','version'=>'0.1.0']];
        break;
    case 'ping':
        $result = (object)[];
        break;
    case 'tools/list':
        try {
            $result = ['tools'=>bridge_core_mcp_tools(dirname(__DIR__))];
        } catch (RuntimeException $e) {
            mcp_error($id, -32603, 'Tool manifest unavailable', 503);
        }
        break;
    case 'tools/call':
        $name = $params['name'] ?? null;
        if (!is_string($name)) mcp_error($id,-32602,'Invalid tool name');
        $identity = $name !== 'bridge_info' ? bridge_require_oauth() : null;
        $args = $params['arguments'] ?? [];
        if (!is_array($args) || ($args !== [] && array_is_list($args))) mcp_error($id,-32602,'Invalid tool arguments');
        $reply = bridge_core_mcp_call(dirname(__DIR__),$name,$args,$identity);
        if (isset($reply['error'])) mcp_error($id,-32602,$reply['error']);
        // DEV-only, opt-in diagnostics. Never log payloads, paths, tokens or identities.
        if (getenv('BRIDGE_DEV_MCP_DIAGNOSTICS') === '1'
            && (getenv('BRIDGE_ENV') === 'dev')) {
            $decoded = json_decode($reply['text'] ?? '', true);
            $readOk = $name === 'read' && is_array($decoded) && ($decoded['ok'] ?? false) === true;
            $meta = [
                'event' => 'mcp_read_dispatch',
                'request_id_hash' => substr(hash('sha256', (string)$id), 0, 12),
                'read_ok' => $readOk,
                'worker_content_present' => $readOk && is_string($decoded['content'] ?? null) && strlen($decoded['content']) > 0,
                'worker_content_chars' => $readOk ? strlen((string)($decoded['content'] ?? '')) : 0,
                'reply_text_bytes' => strlen((string)($reply['text'] ?? '')),
            ];
            if ($name === 'read') error_log('[bridge-dev-mcp] ' . json_encode($meta));
        }
        // Keep read results as ordinary text. JSON-looking tool text is
        // interpreted as structured output by some MCP adapters and can
        // collapse to an empty object when no output schema is declared.
        $toolText = (string)($reply['text'] ?? '');
        if ($name === 'read') $toolText = "Bridge read result:\n" . $toolText;
        $result = ['content'=>[['type'=>'text','text'=>$toolText]]];
        if (!empty($reply['isError'])) $result['isError']=true;
        break;
    default:
        mcp_error($id, -32601, 'Method not found');
}
$responseJson = json_encode(['jsonrpc'=>'2.0','id'=>$id,'result'=>$result], JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE);
if (getenv('BRIDGE_DEV_MCP_DIAGNOSTICS') === '1' && getenv('BRIDGE_ENV') === 'dev'
    && ($request['method'] ?? '') === 'tools/call' && ($params['name'] ?? '') === 'read') {
    // Unique per HTTP request, unlike JSON-RPC IDs which clients may reuse.
    $diagnosticId = bin2hex(random_bytes(8));
    header('X-Bridge-Dev-Diagnostic-Id: ' . $diagnosticId);
    $envelope = is_string($responseJson) ? json_decode($responseJson, true) : null;
    $blocks = $envelope['result']['content'] ?? null;
    $firstBlock = is_array($blocks) ? ($blocks[0] ?? null) : null;
    error_log('[bridge-dev-mcp] ' . json_encode([
        'event' => 'mcp_read_http_response',
        'diagnostic_id' => $diagnosticId,
        'request_id_hash' => substr(hash('sha256', (string)$id), 0, 12),
        'http_status' => http_response_code(),
        'content_type' => 'application/json; charset=utf-8',
        'json_encode_ok' => $responseJson !== false,
        'http_body_bytes' => is_string($responseJson) ? strlen($responseJson) : 0,
        'jsonrpc_ok' => is_array($envelope) && ($envelope['jsonrpc'] ?? null) === '2.0',
        'result_present' => is_array($envelope) && array_key_exists('result', $envelope),
        'content_block_count' => is_array($blocks) ? count($blocks) : null,
        'first_block_type' => is_array($firstBlock) ? ($firstBlock['type'] ?? null) : null,
        'first_block_text_bytes' => is_array($firstBlock) && is_string($firstBlock['text'] ?? null) ? strlen($firstBlock['text']) : null,
    ]));
}
echo $responseJson;
