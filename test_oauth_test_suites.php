<?php
declare(strict_types=1);
if (PHP_SAPI !== 'cli') exit(1);
require_once __DIR__ . '/lib/bridge_core.php';
$cases = [
    ['internal', 'blacksheep-storm', true],
    ['internal', 'blacksheep-bridge', true],
    ['playbook', 'blacksheep-core', true],
    ['playbook', 'blacksheep-bridge', true],
    ['worktree_syntax', 'blacksheep-storm', true],
    ['worktree_syntax', 'blacksheep-bridge', false],
    ['worktree_syntax', null, false],
    ['acceptance', 'blacksheep-storm', false],
    ['acceptance', 'blacksheep-bridge', true],
    ['install', 'blacksheep-storm', false],
    ['', 'blacksheep-storm', false],
];
foreach ($cases as [$suite, $project, $expected]) {
    if (bridge_core_dev_test_suite_allowed($suite, $project) !== $expected) {
        fwrite(STDERR, "FAIL: unexpected suite authorization\n");
        exit(1);
    }
}
if (!in_array('git_history', bridge_core_actions(), true)) { fwrite(STDERR, "FAIL: git_history missing from MCP action registry\n"); exit(1); }
if (!in_array('git_status', bridge_core_actions(), true)) { fwrite(STDERR, "FAIL: git_status missing from MCP action registry\n"); exit(1); }
echo count($cases) . " suite policy cases passed\n";
