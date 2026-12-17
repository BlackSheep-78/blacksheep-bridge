<?php
declare(strict_types=1);
// DEV regression: verify worker read content and SHA-256 regardless of wire encoding.
require_once __DIR__ . '/../lib/bridge_core.php';
$root = dirname(__DIR__);
$path = 'blacksheep.json';
$expected = file_get_contents($root . '/' . $path);
if ($expected === false) { fwrite(STDERR, "Fixture unavailable\n"); exit(2); }
$result = bridge_core_dispatch($root, ['action'=>'read','project'=>'blacksheep-bridge','path'=>$path,'environment'=>'dev']);
if (($result['ok'] ?? false) !== true) {
    fwrite(STDERR, "Worker read failed: " . json_encode($result) . "\n"); exit(1);
}
$encoding = $result['encoding'] ?? 'utf-8';
$content = $result['content'] ?? null;
if (!is_string($content)) { fwrite(STDERR, "Missing content string\n"); exit(1); }
if ($encoding === 'base64') {
    $content = base64_decode($content, true);
    if ($content === false) { fwrite(STDERR, "Invalid base64 content\n"); exit(1); }
} elseif ($encoding !== 'utf-8' && $encoding !== 'utf8') {
    fwrite(STDERR, "Unsupported encoding: " . (string)$encoding . "\n"); exit(1);
}
$expectedHash = hash('sha256', $expected);
$actualHash = hash('sha256', $content);
if ($content !== $expected || $actualHash !== $expectedHash ||
    ($result['sha256'] ?? null) !== $actualHash) {
    fwrite(STDERR, "Read mismatch: encoding=$encoding expected=$expectedHash decoded=$actualHash returned=" . ($result['sha256'] ?? 'missing') . "\n");
    exit(1);
}
echo "DEV worker read content and SHA-256 verified (encoding=$encoding)\n";
