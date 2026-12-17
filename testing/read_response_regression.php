<?php
declare(strict_types=1);
// Run on DEV only: php testing/read_response_regression.php
require_once __DIR__ . '/../lib/bridge_core.php';
$root = dirname(__DIR__);
$path = 'blacksheep.json';
$expected = file_get_contents($root . '/' . $path);
if ($expected === false) { fwrite(STDERR, "Fixture unavailable\n"); exit(2); }
$result = bridge_core_dispatch($root, ['action'=>'read','project'=>'blacksheep-bridge','path'=>$path,'environment'=>'dev']);
if (($result['ok'] ?? false) !== true) {
    fwrite(STDERR, "Worker read failed: " . json_encode($result) . "\n"); exit(1);
}
if (($result['content'] ?? null) !== $expected ||
    ($result['sha256'] ?? null) !== hash('sha256', $expected)) {
    fwrite(STDERR, "Read response missing or corrupted content/version: " . json_encode(array_keys($result)) . "\n");
    exit(1);
}
echo "DEV worker read content and SHA-256 verified\n";
