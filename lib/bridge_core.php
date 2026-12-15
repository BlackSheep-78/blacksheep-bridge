<?php
declare(strict_types=1);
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
