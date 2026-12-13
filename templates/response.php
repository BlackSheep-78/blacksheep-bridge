<?php
// Presentation only: record this file when it is actually included.
$response['trace'][] = array('file' => 'templates/response.php', 'step' => 'html_template_rendered', 'ok' => true);
$responseJson = json_encode($response, JSON_PRETTY_PRINT | JSON_UNESCAPED_SLASHES);
?>
<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Blacksheep Bridge</title>
<style>body{font:18px system-ui;max-width:760px;margin:40px auto;padding:0 20px;background:#10202c;color:#eef6fa}a{color:#65dfce}li{margin:20px 0}small{color:#b9c9d3}</style></head>
<body><h1>Bridge diagnostics</h1><p><a href="<?= htmlspecialchars($bridgeUrl, ENT_QUOTES, 'UTF-8') ?>">API discovery (JSON)</a></p><p>Choose a read-only test. Each response lists the completed steps; an error identifies where the test stopped.</p>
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
<p><small>Token sent in X-Bridge-Token. Prototype transport: HTTP is temporarily enabled. Commands are restricted to this list.</small></p></form>
<section aria-live="polite" aria-busy="false" id="results"><h2>Test result</h2><p id="summary"><?php echo htmlspecialchars(($response["ok"] ?? false) ? "Response received" : "Request failed", ENT_QUOTES, "UTF-8"); ?></p><ol id="steps"></ol><pre id="details" style="white-space:pre-wrap;overflow-wrap:anywhere"><?php echo htmlspecialchars($responseJson, ENT_QUOTES | ENT_SUBSTITUTE, "UTF-8"); ?></pre></section>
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
        item.textContent = (step.ok ? 'Passed: ' : 'Failed: ') + step.step.replaceAll('_', ' ') + (step.file ? ' [' + step.file + ']' : '');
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
