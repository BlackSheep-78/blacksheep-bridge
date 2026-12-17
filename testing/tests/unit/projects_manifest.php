<?php
declare(strict_types=1);
require_once dirname(__DIR__, 3) . '/lib/bridge_core.php';
$root = sys_get_temp_dir() . '/bridge-manifest-' . bin2hex(random_bytes(6));
mkdir($root . '/var/config', 0700, true);
$source = dirname(__DIR__, 3) . '/tools.manifest.json';
$original = file_get_contents($source);
file_put_contents($root . '/tools.manifest.json', $original);
$instance = ['schema_version'=>4,'application_root'=>$root,'permissions'=>['projects','read'],'environment'=>'dev'];
file_put_contents($root.'/var/config/instance.json', json_encode($instance));
putenv('BRIDGE_OAUTH_CLIENT_ID=test-client');
putenv('BRIDGE_OAUTH_ALLOW_ACTIONS');
putenv('BRIDGE_OAUTH_ALLOW_PROJECTS');
$owner = ['subject'=>'test-owner','client_id'=>'test-client','expires_at'=>time()+3600];
$count = 0;
function check(bool $ok, string $label): void {
    global $count;
    if (!$ok) throw new RuntimeException('FAIL: ' . $label);
    ++$count; echo 'PASS: ' . $label . PHP_EOL;
}
function execute(array $args=[], string $transport='mcp', ?array $principal=null, ?array $config=null): array {
    global $root,$instance;
    return bridge_manifest_execute_projects($root,$args,$transport,$config ?? $instance,$principal);
}
try {
    $tools = bridge_core_mcp_tools($root);
    $project = array_values(array_filter($tools, fn($t)=>$t['name']==='projects'))[0];
    check(!isset($project['x-bridge']) && $project['annotations']['readOnlyHint']===true, 'MCP exposes standard fields only');
    check(execute([], 'mcp')['error']==='Action not authorized', 'Missing identity denied');
    check(execute([], 'mcp', ['subject'=>'test-owner','client_id'=>'wrong','expires_at'=>time()+50])['_http']===403, 'Wrong OAuth client denied');
    check(execute([], 'mcp', ['subject'=>'test-owner','client_id'=>'test-client','expires_at'=>time()-1])['_http']===403, 'Expired identity denied');
    check(execute([], 'mcp', ['client_id'=>'test-client','expires_at'=>time()+50])['_http']===403, 'Missing owner subject denied');
    check(execute([], 'mcp', $owner, ['permissions'=>[]])['_http']===403, 'Instance permission still required');
    check(execute(['action'=>'read'], 'mcp', $owner)['_http']===400, 'Action override denied');
    check(execute(['subject'=>'another-user'], 'mcp', $owner)['_http']===400, 'Caller identity argument denied');
    check(execute(['environment'=>'live'], 'mcp', $owner)['_http']===400, 'Cross-environment request denied');
    check(execute(['environment'=>1], 'mcp', $owner)['_http']===400, 'Wrong argument type denied');
    check(execute([], 'rest', null)['_http']===403, 'REST without validated credential denied');
    check(execute([], 'mcp', $owner)['error']==='Deployment manager unavailable', 'MCP reaches worker without environment activation flag');
    check(execute([], 'rest', ['deployment_token_validated'=>true])['error']==='Deployment manager unavailable', 'REST reaches same worker path');
    $reply=bridge_core_mcp_call($root,'projects',[],$owner);
    check(json_decode($reply['text'],true)['error']==='Deployment manager unavailable', 'Real MCP core routes projects through manifest');
    check((bridge_core_mcp_call($root,'read',[],$owner)['error']??'')==='OAuth Bridge execution not enabled', 'Unmigrated tool retains execution gate');
    $manifest=json_decode($original,true); $manifest['tools'][0]['x-bridge']['enabled']=false;
    file_put_contents($root.'/tools.manifest.json',json_encode($manifest));
    check(execute([], 'mcp', $owner)['_http']===403 && execute([], 'rest', ['deployment_token_validated'=>true])['_http']===403, 'Global disable applies to both transports');
    check(!in_array('projects',array_column(bridge_core_mcp_tools($root),'name'),true), 'Disabled tool omitted from MCP discovery');
    $manifest=json_decode($original,true); $manifest['tools'][0]['x-bridge']['transports']=['rest'];
    file_put_contents($root.'/tools.manifest.json',json_encode($manifest));
    check(execute([], 'mcp', $owner)['_http']===403, 'Transport restriction enforced');
    $manifest['tools'][0]['x-bridge']['handler']='system';
    file_put_contents($root.'/tools.manifest.json',json_encode($manifest));
    check(execute([], 'rest', ['deployment_token_validated'=>true])['_http']===503, 'Unknown handler fails closed');
    file_put_contents($root.'/tools.manifest.json','{bad json');
    check(execute([], 'mcp', $owner)['_http']===503, 'Malformed manifest fails closed');
    unlink($root.'/tools.manifest.json');
    check(execute([], 'mcp', $owner)['_http']===503, 'Missing manifest fails closed');
    echo $count . " checks passed\n";
} finally {
    @unlink($root.'/tools.manifest.json'); unlink($root.'/var/config/instance.json');
    rmdir($root.'/var/config'); rmdir($root.'/var'); rmdir($root);
}
