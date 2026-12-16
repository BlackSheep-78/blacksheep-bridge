<?php
/** Minimal stateless MCP Streamable HTTP endpoint. No privileged Bridge actions. */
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
        $result = ['tools'=>[[
            'name'=>'bridge_info',
            'description'=>'Return non-sensitive static information about this MCP adapter. Does not access projects, files, or private Bridge data.',
            'inputSchema'=>['type'=>'object','properties'=>(object)[],'additionalProperties'=>false]
        ],[
            'name'=>'private_ping',
            'description'=>'Return synthetic data only after OAuth authentication.',
            'inputSchema'=>['type'=>'object','properties'=>(object)[],'additionalProperties'=>false]
        ],[
            'name'=>'oauth_status',
            'description'=>'Verify OAuth bearer authentication without exposing private Bridge data.',
            'inputSchema'=>['type'=>'object','properties'=>(object)[],'additionalProperties'=>false]
        ]]];
        break;
    case 'tools/call':
        if (($params['name'] ?? null) === 'private_ping') {
            bridge_require_oauth();
            $args = $params['arguments'] ?? [];
            if (!is_array($args) || count($args) !== 0) mcp_error($id, -32602, 'private_ping accepts no arguments');
            $result = ['content'=>[['type'=>'text','text'=>json_encode(['private'=>true,'message'=>'Authorized'])]]];
            break;
        }
        if (($params['name'] ?? null) === 'oauth_status') {
            $args = $params['arguments'] ?? [];
            if (!is_array($args) || count($args) !== 0) mcp_error($id, -32602, 'oauth_status accepts no arguments');
            bridge_require_oauth();
            $result = ['content'=>[['type'=>'text','text'=>'OAuth authentication verified']]];
            break;
        }
        if (($params['name'] ?? null) !== 'bridge_info') {
            // Fail closed: private tools remain unavailable until a trusted
            // authorization server and per-project permissions are wired up.
            // Authenticate before any future private operation. No private
            // tools are registered or enabled by this patch.
            bridge_require_oauth();
            mcp_error($id, -32602, 'Unknown tool');
        }
        $args = $params['arguments'] ?? [];
        if (!is_array($args) || count($args) !== 0) mcp_error($id, -32602, 'bridge_info accepts no arguments');
        $result = ['content'=>[['type'=>'text','text'=>bridge_core_public_info()]]];
        break;
    default:
        mcp_error($id, -32601, 'Method not found');
}
echo json_encode(['jsonrpc'=>'2.0','id'=>$id,'result'=>$result], JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE);
