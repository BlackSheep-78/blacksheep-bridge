<?php
declare(strict_types=1);
$d=json_decode((string)file_get_contents(dirname(__DIR__).'/documentation/progress.json'),true);$roots=$d['steps']??[];$roots[]=$d['goal']??[];$subs=$d['subtasks']??[];
$v1Tasks=array_merge(array_values(array_filter($d['steps']??[],fn($x)=>(int)($x['task_number']??0)<=7)),$subs);
$v1Total=count($v1Tasks);$v1Done=count(array_filter($v1Tasks,fn($x)=>($x['status']??'')==='done'));$v1Remaining=$v1Total-$v1Done;
$proposals=array_values(array_filter($d['proposals']??[],fn($x)=>is_array($x)&&($x['status']??'proposed')==='proposed'));
function proposalCard(array $p):string{
 $title=h((string)($p['title']??'Untitled proposal'));
 $reason=h((string)($p['reason']??''));
 $deps=$p['dependencies']??[];
 $dependencyText=is_array($deps)?implode(', ',array_map('strval',$deps)):'';
 return '<article class="proposal"><strong>'.$title.'</strong><small>Proposed - awaiting decision</small><p>'.$reason.'</p>'.($dependencyText!==''?'<small>Depends on: '.h($dependencyText).'</small>':'').'</article>';
}
function currentTask(array $subs):int{
 $byId=[];foreach($subs as $task)$byId[(int)$task['task_number']]=$task;
 $selected=0;$bestDepth=-1;
 foreach($subs as $task){
  if(($task['status']??'')!=='in_progress')continue;
  $depth=0;$parent=(int)($task['parent_task']??0);$seen=[];
  while($parent && isset($byId[$parent]) && !isset($seen[$parent])){$seen[$parent]=true;$depth++;$parent=(int)($byId[$parent]['parent_task']??0);}
  if($depth>$bestDepth){$bestDepth=$depth;$selected=(int)$task['task_number'];}
 }
 return $selected;
}
$currentTask=(int)($d['current']['task_number']??0);
if($currentTask<=0)$currentTask=currentTask($subs);
function h(string $v):string{return htmlspecialchars($v,ENT_QUOTES|ENT_SUBSTITUTE,'UTF-8');}
function sc(string $s):string{return match($s){'done'=>'done','in_progress'=>'active','blocked'=>'blocked','unknown'=>'unknown','proposed'=>'proposed',default=>'todo'};}
function si(string $s):string{return match($s){'done'=>'OK','in_progress'=>'*','blocked'=>'!','unknown'=>'?','proposed'=>'+',default=>'o'};}
function sl(string $s):string{return match($s){'done'=>'Done','in_progress'=>'In progress','blocked'=>'Blocked','unknown'=>'Unknown','proposed'=>'Proposed - awaiting voice direction',default=>'Not done'};}
function dt(?string $v):string{if(!$v)return '';try{return(new DateTimeImmutable($v))->format('H:i');}catch(Throwable){return $v;}}
function dur(array $n):string{$a=$n['started_at']??null;if(!$a)return '';try{$s=new DateTimeImmutable($a);$e=!empty($n['finished_at'])?new DateTimeImmutable($n['finished_at']):new DateTimeImmutable('now',new DateTimeZone('Europe/Paris'));$m=max(0,intdiv($e->getTimestamp()-$s->getTimestamp(),60));return($m>=60?intdiv($m,60).'h ':'').($m%60).'m';}catch(Throwable){return '';}}
function label(array $n):string{return (string)($n['task_label']??$n['task_number']??'?');}
function card(array $n):string{$s=(string)($n['status']??'todo');$a=$n['started_at']??null;$f=$n['finished_at']??null;$t='';if($a){$t='<div class="timing"><span>Started '.h(dt($a)).'</span>';if($f)$t.='<span>Finished '.h(dt($f)).'</span><span>Duration '.h(dur($n)).'</span>';else $t.='<span>Elapsed '.h(dur($n)).'</span>';$t.='</div>';}$phase=(($n['phase']??'')==='usable_temporary')?'<small class="partial-label">Usable - more to do</small>':'';return '<div id="task-'.(int)($n['task_number']??0).'" class="node '.h((($n['phase']??'')==='usable_temporary')?'partial':sc($s)).'"><span class="num">'.h(label($n)).'</span><span class="ico">'.h(si($s)).'</span><div class="copy"><strong>'.h((string)($n['title']??'Untitled')).'</strong><small>'.h(sl($s)).'</small>'.$phase.$t.'</div>'.((($n['phase']??'')==='usable_temporary')?'<span class="partial-arrow" aria-label="Pending subtasks below">&#8595;</span>':'').'</div>'; }
function childrenOf(int $id,array $subs):array{return array_values(array_filter($subs,fn($x)=>(int)($x['parent_task']??0)===$id));}
function renderChildren(int $parent,array $subs):string{
 $ch=childrenOf($parent,$subs);
 if(!$ch)return '';
 $out='<div class="branch">';
 foreach($ch as $sub){
  $id=(int)($sub['task_number']??0);
  $nested=childrenOf($id,$subs);
  $out.='<div class="branch-item">';
  if($nested){
   $out.='<details class="task-group" open><summary>'.card($sub).'<span class="expand-label">Show / hide subtasks</span></summary>'.renderChildren($id,$subs).'</details>';
  }else{$out.=card($sub);}
  $out.='</div>';
 }
 return $out.'</div>';
}
?><!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Black Sheep Viewer</title><style>
:root{color-scheme:dark;font-family:system-ui,sans-serif;--gap:26px;--rail:28px}*{box-sizing:border-box}body{margin:0;background:#111827;color:#f3f4f6}main{max-width:820px;margin:auto;padding:30px 14px 60px}h1{text-align:center;font-size:1.35rem;margin:0 0 28px}.tree{max-width:650px;margin:auto}.row,.child-row{display:grid;grid-template-columns:var(--rail) 22px minmax(0,1fr);position:relative}.rail{position:relative}.rail:before{content:"";position:absolute;left:50%;top:0;bottom:0;border-left:2px solid #64748b}.row:last-child>.rail:before,.child-row:last-child>.rail:before{bottom:50%}.elbow{position:relative}.elbow:before{content:"";position:absolute;left:-14px;right:0;top:46px;border-top:2px solid #64748b}.content{padding-bottom:var(--gap)}.node{min-height:92px;border:2px solid #64748b;border-radius:999px;display:flex;align-items:center;gap:12px;padding:11px 18px;background:#1f2937}.num{font-weight:800;min-width:34px}.ico{width:40px;height:40px;flex:0 0 40px;border:2px solid currentColor;border-radius:50%;display:grid;place-items:center;font-weight:800;font-size:1.2rem}.copy{flex:1;min-width:0}.copy strong,.copy small{display:block}.copy small{opacity:.72}.timing{display:flex;gap:10px;flex-wrap:wrap;margin-top:5px;font-size:.7rem;opacity:.7}.active{border-color:#f59e0b;color:#fbbf24}.done{border-color:#22c55e;color:#4ade80}.blocked{border-color:#ef4444;color:#f87171}.todo{color:#cbd5e1}.unknown{border-style:dashed}.children{margin-top:var(--gap);margin-left:20px}.child-row>.rail:before{top:calc(-1 * var(--gap))}.child-row>.elbow:before{top:43px}.child-row .node{min-height:86px;border-radius:22px}.legend{text-align:center;margin-top:18px;opacity:.7;font-size:.82rem}@media(max-width:520px){main{padding:18px 10px 40px}.tree{max-width:100%}.row,.child-row{display:block}.rail,.elbow{display:none}.children{margin:8px 0 0 12px;padding-left:10px;border-left:2px solid #64748b}.content{padding-bottom:10px}.node,.child-row .node{width:100%;min-height:64px;border-radius:14px;gap:9px;padding:10px 12px}.num{min-width:30px}.ico{width:28px;height:28px;flex-basis:28px;font-size:.9rem}.copy strong{font-size:.88rem;line-height:1.3;overflow-wrap:anywhere}.copy small{font-size:.76rem}.timing{gap:6px;font-size:.64rem}}
.tree{max-width:700px}.root-task{margin-bottom:14px}.branch{margin:8px 0 12px 12px;padding-left:10px;border-left:2px solid #64748b}.branch-item{margin-bottom:8px}.branch .branch{margin-left:5px;padding-left:7px}.branch .node{min-height:65px;border-radius:14px}.task-group summary{list-style:none;cursor:pointer}.task-group summary::-webkit-details-marker{display:none}.expand-label{display:block;font-size:.72rem;color:#94a3b8;padding:3px 12px}.task-group[open]>.branch{margin-top:6px}.node{width:100%;min-width:0}.copy strong{overflow-wrap:anywhere}@media(max-width:520px){.branch,.branch .branch{margin-left:4px;padding-left:7px}.root-task>.node{border-radius:14px}.branch .node{padding:9px 10px}}.topbar,.bottombar{position:fixed;left:0;right:0;height:1cm;min-height:38px;background:#111827;border-color:#334155;z-index:30;display:flex;align-items:center;justify-content:center;padding:0 12px}.topbar{top:0;border-bottom:1px solid #334155}.bottombar{bottom:0;border-top:1px solid #334155}.bottombar button{background:#1f2937;color:#fbbf24;border:1px solid #f59e0b;border-radius:10px;padding:6px 16px;font:inherit;font-weight:700;cursor:pointer}main{padding-top:calc(1cm + 20px);padding-bottom:calc(1cm + 30px)}.node{scroll-margin-top:calc(1cm + 12px)}@media(max-width:520px){main{padding-top:calc(1cm + 16px);padding-bottom:calc(1cm + 26px)}}.bottombar{height:1.6cm;min-height:60px;padding:0 10px}.bottombar button{width:100%;height:calc(100% - 12px);border-radius:12px;font-size:1.05rem}main{padding-bottom:calc(1.6cm + 30px)}@media(max-width:520px){main{padding-bottom:calc(1.6cm + 26px)}}.topbar{height:1.35cm;min-height:51px;font-size:1rem;font-weight:600}.bottombar{height:1.6cm;min-height:60px;padding:0 12px}.bottombar button{width:100%;min-width:0;max-width:none;height:calc(100% - 12px);padding:6px 20px;font-size:1rem}main{padding-top:calc(1.35cm + 20px)}.node{scroll-margin-top:calc(1.35cm + 12px)}@media(max-width:520px){main{padding-top:calc(1.35cm + 16px)}}.proposals{max-width:700px;margin:0 auto 18px}.proposal{border:1px solid #a78bfa;border-radius:12px;background:#25223b;padding:12px;margin:8px 0}.proposal strong,.proposal small{display:block}.proposal small{color:#c4b5fd}.proposal p{margin:7px 0;font-size:.86rem}.node.proposed{border-color:#a78bfa;color:#ddd6fe}.node.proposed .ico{border-color:#a78bfa}.node .copy small{line-height:1.35}.node.partial{border-color:#22c55e;color:#86efac}.node.partial .ico{border-color:#f59e0b;color:#fbbf24}.node.partial .ico:after{content:"";width:6px;height:6px;background:#f59e0b;border-radius:50%;position:absolute;transform:translate(15px,-15px)}.node.partial .ico{position:relative}.node .partial-label{color:#fbbf24;font-weight:700}.node.partial{position:relative;border:2px solid #22c55e;color:#86efac;padding-bottom:26px;background:#18362b}.node.partial .ico{border-color:#22c55e;color:#86efac}.node.partial .ico:after{display:none}.node.partial .partial-label{color:#fdba74;font-weight:800;font-size:.8rem}.partial-arrow{position:absolute;right:10px;bottom:7px;display:grid;place-items:center;width:34px;height:34px;border-radius:10px;background:#f59e0b;color:#111827;font-size:1.7rem;font-weight:900;line-height:1;border:2px solid #f97316}.node.partial .copy{padding-right:38px}.task-group>summary{position:relative}.task-group>summary>.node{padding-left:12px}.node.partial .ico{border-color:#f59e0b;color:#fbbf24}.node.partial .partial-arrow{right:12px;bottom:50%;transform:translateY(50%);width:38px;height:38px;border:2px solid #f59e0b;border-radius:10px;background:#5b3512;color:#ffb020;font-size:1.8rem;box-shadow:0 0 0 2px rgba(245,158,11,.15)}.node.partial .copy{padding-right:32px}.node.partial .partial-arrow{width:19px;height:19px;font-size:.9rem;border-width:1px;border-radius:7px;right:7px;bottom:7px;transform:none}</style></head><body><header class="topbar"><span id="milestone-count">Bridge v1: <?= $v1Done ?> done / <?= $v1Remaining ?> remaining</span></header><main><h1>Black Sheep Viewer</h1><?php if($proposals):?><section class="proposals"><h2>Proposed tasks</h2><?php foreach($proposals as $proposal)echo proposalCard($proposal);?></section><?php endif;?><div class="tree"><?php foreach($roots as $n):?><div class="root-task"><?=card($n)?><?=renderChildren((int)($n['task_number']??0),$subs)?></div><?php endforeach;?></div><div class="legend">OK Done | * In progress | o Not done | ! Blocked | ? Unknown</div></main><nav class="bottombar"><button id="current-task-button" data-task="<?= $currentTask ?>" type="button" onclick="jumpToCurrent()">Current task: A<?= $currentTask ?></button></nav><script>
function jumpToCurrent(){
 const button=document.getElementById('current-task-button');
 const target=document.getElementById('task-'+button.dataset.task);
 if(!target)return;
 let p=target.parentElement;
 while(p){if(p.tagName==='DETAILS')p.open=true;p=p.parentElement;}
 target.scrollIntoView({behavior:'smooth',block:'start'});
}
async function refreshTasks(){
 if(document.hidden)return;
 try{
  const response=await fetch(location.pathname+location.search,{cache:'no-store'});
  if(!response.ok)return;
  const doc=new DOMParser().parseFromString(await response.text(),'text/html');
  const nextProposals=doc.querySelector('.proposals');
  const oldProposals=document.querySelector('.proposals');
  if(nextProposals&&oldProposals)oldProposals.replaceWith(nextProposals);
  else if(nextProposals&&!oldProposals)document.querySelector('.tree')?.before(nextProposals);
  else if(!nextProposals&&oldProposals)oldProposals.remove();
  const incoming=doc.querySelector('.tree');
  const existing=document.querySelector('.tree');
  if(!incoming||!existing)return;
  if(incoming.innerHTML!==existing.innerHTML){
   const expanded=new Map();
   existing.querySelectorAll('details.task-group').forEach(group=>{
    const node=group.querySelector(':scope > summary .node[id]');
    if(node)expanded.set(node.id,group.open);
   });
   incoming.querySelectorAll('details.task-group').forEach(group=>{
    const node=group.querySelector(':scope > summary .node[id]');
    if(node&&expanded.has(node.id))group.open=expanded.get(node.id);
   });
   existing.replaceWith(incoming);
  }
  const newMilestone=doc.getElementById('milestone-count');
  const oldMilestone=document.getElementById('milestone-count');
  if(newMilestone&&oldMilestone)oldMilestone.textContent=newMilestone.textContent;
  const next=doc.getElementById('current-task-button');
  const button=document.getElementById('current-task-button');
  if(next&&button){button.dataset.task=next.dataset.task;button.textContent=next.textContent;}
 }catch(error){/* Keep the last good tree when offline. */}
}
setInterval(refreshTasks,15000);
document.addEventListener('visibilitychange',()=>{if(!document.hidden)refreshTasks();});
</script></body></html>