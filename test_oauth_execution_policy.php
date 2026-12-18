<?php
declare(strict_types=1);
if (PHP_SAPI !== 'cli') exit(1);
require_once __DIR__ . '/lib/oauth_execution_policy.php';
function checkPolicy(bool $ok, string $message): void { if (!$ok) throw new RuntimeException($message); }
putenv('BRIDGE_OAUTH_CLIENT_ID=validated-client');
$identity = ['client_id'=>'validated-client', 'subject'=>'owner', 'expires_at'=>time()+3600];
$instance = ['environment'=>'dev', 'permissions'=>['test','status','diff','git_status','git_history','commit','push','install','write','scan','search','mkdir','pull','clone_repository','create_repository']];
foreach (['diff','git_status','git_history','commit','push','scan','search','mkdir','pull','install','clone_repository','create_repository'] as $action)
    checkPolicy(bridge_oauth_execution_allowed($instance,$action,$identity),"Expected DEV approval: $action");
foreach (['test','status','write','unknown'] as $action)
    checkPolicy(!bridge_oauth_execution_allowed($instance,$action,$identity),"Unexpected approval: $action");
foreach (['live','prod','staging',''] as $environment) {
    $other=$instance; $other['environment']=$environment;
    checkPolicy(!bridge_oauth_execution_allowed($other,'commit',$identity),"Non-DEV approval: $environment");
}
foreach ([null,[],['client_id'=>'validated-client'],['client_id'=>'other','subject'=>'owner','expires_at'=>time()+3600],
          ['client_id'=>'validated-client','subject'=>'owner','expires_at'=>time()-1]] as $bad)
    checkPolicy(!bridge_oauth_execution_allowed($instance,'commit',$bad),'Invalid identity accepted');
$restricted=$instance; $restricted['permissions']=[];
checkPolicy(!bridge_oauth_execution_allowed($restricted,'commit',$identity),'Missing worker permission accepted');
putenv('BRIDGE_OAUTH_CLIENT_ID');
checkPolicy(!bridge_oauth_execution_allowed($instance,'commit',$identity),'Missing configured client accepted');
echo "PASS: DEV OAuth execution policy boundary tests\n";
