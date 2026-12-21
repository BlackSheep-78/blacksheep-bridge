<?php
declare(strict_types=1);
$nonce = base64_encode(random_bytes(18));
header('Content-Type: text/html; charset=UTF-8');
header('Cache-Control: no-store');
header('X-Content-Type-Options: nosniff');
header("Content-Security-Policy: default-src 'none'; style-src 'unsafe-inline'; script-src 'nonce-{$nonce}'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'");
// Only deliberate, authenticated Bridge-published messages are displayed here.
// Never expose private execution job logs through the public TV dashboard.
function dashboardMessage(): ?array {
    $path=dirname(__DIR__).'/dashboard-message.log';
    if (is_link($path)||!is_file($path)||!is_readable($path)) return null;
    $raw=@file_get_contents($path,false,null,0,8193);
    if (!is_string($raw)||strlen($raw)>8192) return null;
    $m=json_decode($raw,true);
    if (!is_array($m)||($m['version']??null)!==1) return null;
    foreach (['id','title','message','kind','status'] as $field) if (!is_string($m[$field]??null)) return null;
    if (!preg_match('/^[a-zA-Z0-9_-]{1,80}$/D',$m['id'])||strlen($m['title'])>128||strlen($m['message'])>4096) return null;
    if (!in_array($m['kind'],['text','execution'],true)||!in_array($m['status'],['info','running','passed','failed','warning'],true)) return null;
    return ['id'=>$m['id'],'title'=>$m['title'],'message'=>$m['message'],'kind'=>$m['kind'],'status'=>$m['status']];
}
if (($_GET['message']??null)==='1') {
    header('Content-Type: application/json; charset=UTF-8');
    echo json_encode(['message'=>dashboardMessage()],JSON_INVALID_UTF8_SUBSTITUTE);
    exit;
}
$types=['system','server','service','project','repository','deployment','domain'];
function coreRule(string $relative): array {
    $allowed=['dashboard-table-layout.json','dashboard-state.json','dashboard-tables/system.json','dashboard-tables/server.json','dashboard-tables/service.json','dashboard-tables/project.json','dashboard-tables/repository.json','dashboard-tables/deployment.json','dashboard-tables/domain.json','dashboard-tables/relationships.json'];
    if (!in_array($relative,$allowed,true)) return [];
    $path=dirname(__DIR__,2).'/blacksheep-core/rules/'.$relative;
    if (!is_file($path)||!is_readable($path)) return [];
    $raw=@file_get_contents($path,false,null,0,262145);
    if (!is_string($raw)||strlen($raw)>262144) return [];
    $d=json_decode($raw,true);
    return is_array($d)&&($d['version']??null)===1?$d:[];
}
$rows=[];$ids=[];$missing=[];
foreach ($types as $type) {
    $d=coreRule('dashboard-tables/'.$type.'.json');
    if (($d['type']??null)!==$type||!is_array($d['rows']??null)||count($d['rows'])>250){$missing[]=$type;continue;}
    foreach ($d['rows'] as $n) {
        if (!is_array($n)||!is_string($n['id']??null)||!preg_match('/^[a-zA-Z0-9_-]{1,80}$/D',$n['id'])||isset($ids[$n['id']])||!is_string($n['label']??null)) continue;
        $ids[$n['id']]=true;$r=['id'=>$n['id'],'type'=>$type,'label'=>$n['label']];
        foreach(['description','status'] as $field) if(is_string($n[$field]??null))$r[$field]=$n[$field];
        $rows[]=$r;
    }
}
$rels=coreRule('dashboard-tables/relationships.json');$edges=[];
if(is_array($rels['edges']??null)&&count($rels['edges'])<=2000)foreach($rels['edges'] as $e){
    if(is_array($e)&&is_string($e['source']??null)&&is_string($e['target']??null)&&isset($ids[$e['source']],$ids[$e['target']])&&is_string($e['label']??null))$edges[]=['source'=>$e['source'],'target'=>$e['target'],'label'=>$e['label']];
}
else $missing[]='relationships';
$layout=coreRule('dashboard-table-layout.json');$state=coreRule('dashboard-state.json');
$payload=['nodes'=>$rows,'edges'=>$edges,'layout'=>$layout,'state'=>$state,'missing'=>$missing];
$json=json_encode($payload,JSON_HEX_TAG|JSON_HEX_AMP|JSON_HEX_APOS|JSON_HEX_QUOT|JSON_INVALID_UTF8_SUBSTITUTE);
?>
<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Blacksheep Dashboard</title>
<style>
*{box-sizing:border-box}html,body{width:100%;height:100%;margin:0;overflow:hidden}
body{display:flex;flex-direction:column;color:#e6edf7;background:radial-gradient(ellipse at 85% 0%,#142535 0%,#0c111a 50%,#090d14 100%);font:16px system-ui,-apple-system,"Segoe UI",sans-serif}
header{flex:0 0 auto;display:flex;align-items:center;justify-content:space-between;padding:18px 4vw;border-bottom:1px solid #263746;background:#0c121c}h1{font-size:24px;font-weight:600;letter-spacing:.03em;margin:0}
.refresh-number{color:#5de1e0;font-size:36px;line-height:1.15;font-weight:650;font-variant-numeric:tabular-nums}
main{flex:1;min-height:0;display:flex;flex-direction:column;overflow:hidden;padding:15px 3vw 18px;background-image:radial-gradient(circle,rgba(125,162,188,.48) 1px,transparent 1.5px);background-size:40px 40px}
.toolbar{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-shrink:0;margin-bottom:12px}.toolbar-left,.toolbar-right{display:flex;align-items:center;gap:10px;min-width:0}h2{font-size:18px;margin:0;font-weight:600}.meta{color:#a7bacb;font-size:13px}
button{color:#e6edf7;font:inherit;background:#152231;border:1px solid #34495c;border-radius:7px;padding:8px 12px;min-height:36px;cursor:pointer}button:focus,button:hover{outline:2px solid #5de1e0;outline-offset:2px}button:disabled{opacity:.35;cursor:default}
.workspace{flex:1;min-height:0;position:relative;overflow:hidden;border:1px solid #263949;border-radius:12px;background:rgba(8,14,22,.15)}
.world{position:absolute;left:0;top:0;width:1320px;height:740px;transform-origin:0 0}.lines{position:absolute;left:0;top:0;width:1320px;height:740px;pointer-events:none}
.cards{position:absolute;inset:0}.card{width:205px;position:absolute;transform-origin:0 0;border-radius:10px;border:1px solid #3d5669;background:#152230;box-shadow:0 12px 25px rgba(0,0,0,.35);overflow:hidden;transition:opacity .2s,transform .25s,left .25s,top .25s}
.card.focused{border-color:#5de1e0;box-shadow:0 0 0 1px #5de1e0,0 20px 46px #000b}.card.dim{opacity:.30}.card.related{opacity:.70}
.card-heading{display:flex;align-items:center;gap:7px;width:100%;height:47px;min-height:47px;border:0;border-radius:0;background:#1f3345;color:#eaf5fb;padding:8px 10px;text-align:left;font-size:16px;font-weight:650;white-space:nowrap;overflow:hidden}
.group-dot{width:9px;height:9px;border-radius:50%;flex:none}.card-title{flex:1;overflow:hidden;text-overflow:ellipsis}.tag{color:#7ee6e3;background:#112a30;border:1px solid #345b62;border-radius:4px;padding:2px 4px;font:600 11px monospace;flex:none}
.row{width:100%;display:flex;align-items:center;gap:7px;height:32px;min-height:32px;border:0;border-top:1px solid #2a3c4b;border-radius:0;background:#142230;padding:4px 9px;text-align:left;font-size:12px;color:#d6e2eb}.row.selected,.row.related{background:#193840}.row-name{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;flex:1}.row:focus,.row:hover{outline-offset:-2px}
.bottom{display:flex;align-items:center;justify-content:space-between;gap:12px;min-height:32px;padding:8px 2px 0;font-size:13px;color:#a8bdce}.bottom strong{color:#5de1e0}.status{overflow:hidden;white-space:nowrap;text-overflow:ellipsis}
.empty{position:absolute;top:45%;width:100%;text-align:center;color:#a8bdce;pointer-events:none}
.flat{position:absolute;inset:16px;background:#111b26;border:1px solid #33495b;border-radius:10px;padding:18px;overflow:hidden}.flat h2{margin-bottom:14px}.flat table{width:100%;border-collapse:collapse;table-layout:fixed;font-size:14px}.flat th,.flat td{border-bottom:1px solid #2c4050;padding:12px 10px;vertical-align:top;text-align:left;overflow-wrap:anywhere;line-height:1.4}.flat th{font-weight:600;color:#5de1e0;background:#1b2b39}.flat td{color:#d1dfeb}.flat tr:nth-child(even){background:#152331}
@media(max-width:620px){main{padding:9px}header{padding:10px 4vw}h1{font-size:18px}.refresh-number{font-size:29px}.toolbar button{font-size:12px;padding:5px 8px}.meta{display:none}.flat{inset:6px;padding:7px}.flat table{font-size:10px}.flat th,.flat td{padding:5px}}
.tree-panel{position:absolute;inset:0;overflow:auto;padding:24px 36px;background:rgba(9,16,25,.94)}.tree-line{margin-left:26px;border-left:1px solid #34495c;padding-left:18px}.tree-item{display:block;width:max-content;min-width:230px;max-width:95%;text-align:left;margin:7px 0;padding:10px 14px;border:1px solid #33485a;border-radius:8px;background:#152230;color:#e6edf7}.tree-item:focus,.tree-item:hover{border-color:#5de1e0}.tree-kind{font:11px monospace;color:#83c5c5;margin-left:12px}.tree-link{color:#d7b778;font-size:12px;margin-left:8px}.tree-help{color:#9ab5c6;margin:0 0 16px}.tree-empty{color:#9ab5c6;margin:12px 0}[hidden]{display:none!important}
.message-window{position:absolute;z-index:20;right:4%;bottom:4%;width:min(720px,92%);max-height:88%;display:flex;flex-direction:column;border:1px solid #5de1e0;border-radius:12px;box-shadow:0 20px 55px #000b;background:#101b28;overflow:hidden}
.message-heading{display:flex;align-items:center;gap:12px;flex-shrink:0;background:#1f3345;border-bottom:1px solid #34495c;padding:11px 15px}
.message-heading h2{flex:1;min-width:0;overflow-wrap:anywhere;font-size:19px}
.message-status{font:650 13px monospace;text-transform:uppercase;color:#5de1e0}
.message-window[data-status="failed"] .message-status{color:#ff9797}
.message-window[data-status="passed"] .message-status{color:#72d9a8}
.message-window[data-status="warning"] .message-status{color:#f0d27c}
.message-heading button{min-height:32px;padding:4px 10px}
.message-body{padding:18px 20px;margin:0;min-height:0;overflow:auto;white-space:pre-wrap;overflow-wrap:anywhere;font:16px/1.65 ui-monospace,SFMono-Regular,Consolas,monospace;color:#e6edf7}
@media(max-width:620px){.message-heading{padding:8px}.message-heading h2{font-size:15px}.message-body{font-size:12px;padding:10px}.message-window{right:3%;bottom:3%;width:94%}}
</style>
</head>
<body>
<header><h1>Blacksheep Dashboard</h1><span id="refresh-count" class="refresh-number" role="timer" aria-label="Seconds until page refresh">15</span></header>
<main>
<div class="toolbar"><div class="toolbar-left"><h2 id="view-title">Infrastructure</h2><span id="count" class="meta"></span></div><div class="toolbar-right"><button id="overview">Overview</button><button id="explore">Explore tree</button><button id="flatten" disabled>Flatten</button></div></div>
<div class="workspace" id="workspace">
<div class="world" id="world"><canvas class="lines" id="lines" aria-hidden="true"></canvas><div class="cards" id="cards"></div></div>
<section class="message-window" id="message-window" aria-live="polite" aria-labelledby="message-title" hidden>
<div class="message-heading"><h2 id="message-title">Message</h2><span id="message-status" class="message-status"></span><button type="button" id="message-close" aria-label="Close message">Close</button></div>
<pre id="message-body" class="message-body"></pre>
</section>
<div class="flat" id="flat" hidden></div><div class="tree-panel" id="tree" hidden></div><div class="empty" id="empty" hidden>Core table data is not available.</div>
</div>
<div class="bottom"><span id="status" class="status"></span><span id="selection" class="status"></span></div>
</main>
<script nonce="<?= htmlspecialchars($nonce,ENT_QUOTES,'UTF-8') ?>">
(function(){
var data=<?= $json ?: '{"nodes":[],"edges":[],"layout":{},"state":{},"missing":[]}' ?>;
var nodes=data.nodes,edges=data.edges,lookup={},groups={},tables=[],rowTags=data.layout.rowTags||{},focus=null,selected=null,view='cloud',revision=-1;
var treeRoot=null,treeOpen={},treePath=[];
var colors={system:'#5de1e0',server:'#72d9a8',service:'#f0b976',project:'#8cabff',repository:'#c2a8ff',deployment:'#f0d27c',domain:'#eaa5c0'};
var defaults=[{type:'system',title:'System',tag:'T1',x:30,y:85},{type:'server',title:'Servers',tag:'T2',x:30,y:270},{type:'service',title:'Services',tag:'T3',x:30,y:460},{type:'project',title:'Projects',tag:'T4',x:295,y:190},{type:'repository',title:'Repositories',tag:'T5',x:565,y:55},{type:'deployment',title:'Deployments',tag:'T6',x:800,y:265},{type:'domain',title:'Domains',tag:'T7',x:1080,y:85}];
var types=Object.keys(colors),WORLD_W=1320,WORLD_H=740,WIDTH=205,HEADER=47,ROW=32,positions={};
function el(id){return document.getElementById(id)}function text(id,v){el(id).textContent=v}
for(var i=0;i<types.length;i++)groups[types[i]]=[];
for(var i=0;i<nodes.length;i++){lookup[nodes[i].id]=nodes[i];if(groups[nodes[i].type])groups[nodes[i].type].push(nodes[i])}
var layout=Array.isArray(data.layout.tables)?data.layout.tables:defaults;
for(var i=0;i<layout.length;i++){var t=layout[i];if(groups[t.type]&&typeof t.title==='string'&&typeof t.x==='number'&&typeof t.y==='number')tables.push(t)}
function table(type){for(var i=0;i<tables.length;i++)if(tables[i].type===type)return tables[i];return null}
function related(id){var list=[],seen={};for(var i=0;i<edges.length;i++){var e=edges[i],other=e.source===id?e.target:e.target===id?e.source:null;if(other&&lookup[other]&&!seen[other]){seen[other]=true;list.push(lookup[other])}}return list}
function save(){try{sessionStorage.setItem('blacksheep-cloud-state',JSON.stringify({focus:focus,selected:selected,view:view,treeRoot:treeRoot,treeOpen:treeOpen,revision:revision}))}catch(e){}}
function load(){try{return JSON.parse(sessionStorage.getItem('blacksheep-cloud-state')||'null')}catch(e){return null}}
function choose(type,id){focus=type;selected=id||null;view='cloud';render();save()}
function overview(){focus=null;selected=null;view='cloud';render();save()}
function fit(){var box=el('workspace'),scale=Math.min(1.35,box.clientWidth/WORLD_W,box.clientHeight/WORLD_H);el('world').style.transform='translate('+((box.clientWidth-WORLD_W*scale)/2)+'px,'+((box.clientHeight-WORLD_H*scale)/2)+'px) scale('+scale+')'}
function tag(label){var s=document.createElement('span');s.className='tag';s.textContent=label;return s}
function drawCloud(){
  var cards=el('cards'),canvas=el('lines'),ctx=canvas.getContext('2d'),connected={},connectedTypes={};cards.textContent='';positions={};
  if(focus){var base=selected?[lookup[selected]]:groups[focus];for(var i=0;i<base.length;i++)if(base[i]){var rs=related(base[i].id);for(var j=0;j<rs.length;j++){connected[rs[j].id]=true;connectedTypes[rs[j].type]=true}}}
  for(var i=0;i<tables.length;i++)(function(t){
    var isFocus=t.type===focus,scale=isFocus?1.32:1,height=HEADER+ROW*groups[t.type].length;
    var x=isFocus?WORLD_W/2-WIDTH*scale/2:t.x,y=isFocus?WORLD_H/2-height*scale/2:t.y;
    var card=document.createElement('section');card.className='card'+(isFocus?' focused':focus?(connectedTypes[t.type]?' related':' dim'):'');card.style.left=x+'px';card.style.top=y+'px';card.style.zIndex=isFocus?'3':'1';card.style.transform='scale('+scale+')';
    var button=document.createElement('button'),dot=document.createElement('span'),title=document.createElement('span');button.className='card-heading';dot.className='group-dot';dot.style.backgroundColor=colors[t.type];title.className='card-title';title.textContent=t.title;button.appendChild(dot);button.appendChild(title);if(t.tag)button.appendChild(tag(t.tag));button.onclick=function(){if(focus===t.type&&!selected)overview();else choose(t.type,null)};card.appendChild(button);
    for(var j=0;j<groups[t.type].length;j++)(function(n,index){
      var row=document.createElement('button'),label=document.createElement('span');row.className='row'+(n.id===selected?' selected':connected[n.id]?' related':'');label.className='row-name';label.textContent=n.label;row.title=n.label;if(rowTags[n.id])row.appendChild(tag(rowTags[n.id]));row.appendChild(label);row.onclick=function(){choose(t.type,n.id)};card.appendChild(row);
      positions[n.id]={x:x,y:y+scale*(HEADER+ROW*(index+.5)),width:WIDTH*scale,type:t.type};
    })(groups[t.type][j],j);
    cards.appendChild(card);
  })(tables[i]);
  if(ctx){var ratio=Math.min(window.devicePixelRatio||1,2);canvas.width=WORLD_W*ratio;canvas.height=WORLD_H*ratio;ctx.setTransform(ratio,0,0,ratio,0,0);ctx.clearRect(0,0,WORLD_W,WORLD_H);
    for(var i=0;i<edges.length;i++){var e=edges[i],a=positions[e.source],b=positions[e.target];if(!a||!b)continue;var active=selected?(e.source===selected||e.target===selected):focus&&(a.type===focus||b.type===focus),sx=a.x<b.x?a.x+a.width:a.x,tx=a.x<b.x?b.x:b.x+b.width,m=(sx+tx)/2;
      ctx.strokeStyle=active?'rgba(93,225,224,.9)':focus?'rgba(100,136,157,.12)':'rgba(107,153,181,.48)';ctx.lineWidth=active?2.3:1.2;ctx.beginPath();ctx.moveTo(sx,a.y);ctx.bezierCurveTo(m,a.y,m,b.y,tx,b.y);ctx.stroke()}
  }
  fit();
}
function flatten(){
  var panel=el('flat');panel.textContent='';var heading=document.createElement('h2'),base=selected&&lookup[selected]?[lookup[selected]]:(groups[focus]||[]),relatedTypes=[];
  heading.textContent=(table(focus)?table(focus).title:focus)+' · connected rows';panel.appendChild(heading);
  for(var i=0;i<base.length;i++){var rs=related(base[i].id);for(var j=0;j<rs.length;j++)if(relatedTypes.indexOf(rs[j].type)<0)relatedTypes.push(rs[j].type)}
  var tab=document.createElement('table'),thead=document.createElement('thead'),hr=document.createElement('tr'),th=document.createElement('th');th.textContent=table(focus)?table(focus).title:'Item';hr.appendChild(th);
  for(var i=0;i<relatedTypes.length;i++){var c=document.createElement('th'),t=table(relatedTypes[i]);c.textContent=t?t.title:relatedTypes[i];hr.appendChild(c)}thead.appendChild(hr);tab.appendChild(thead);
  var tbody=document.createElement('tbody');
  for(var i=0;i<base.length;i++){var tr=document.createElement('tr'),cell=document.createElement('td');cell.textContent=base[i].label;tr.appendChild(cell);var rs=related(base[i].id);
    for(var j=0;j<relatedTypes.length;j++){var td=document.createElement('td'),values=[];for(var k=0;k<rs.length;k++)if(rs[k].type===relatedTypes[j])values.push(rs[k].label);td.textContent=values.length?values.join(' · '):'—';tr.appendChild(td)}tbody.appendChild(tr)}
  tab.appendChild(tbody);panel.appendChild(tab);
}
function drawTree(){var panel=el('tree');panel.textContent='';var help=document.createElement('p');help.className='tree-help';help.textContent='Explore connected records across Core JSON tables. Select a record to expand its relationships; repeated records become cross-links.';panel.appendChild(help);function branch(id,parent,ancestors,depth){if(depth>30)return;var n=lookup[id];if(!n)return;var wrap=document.createElement('div');wrap.className='tree-line';var btn=document.createElement('button');btn.className='tree-item';var repeats=ancestors.indexOf(id)!==-1;var children=related(id);var expanded=!!treeOpen[id]&&!repeats;btn.textContent=(repeats?'[link] ':children.length?(expanded?'[-] ':'[+] '):'[-] ')+n.label;var kind=document.createElement('span');kind.className='tree-kind';kind.textContent=n.type+(rowTags[id]?' � '+rowTags[id]:'');btn.appendChild(kind);if(repeats){var link=document.createElement('span');link.className='tree-link';link.textContent='already in path';btn.appendChild(link)}btn.onclick=function(){if(repeats){treeRoot=id;treeOpen={};treeOpen[id]=true}else{treeOpen[id]=!treeOpen[id]}drawTree();save()};wrap.appendChild(btn);parent.appendChild(wrap);if(expanded){if(!children.length){var empty=document.createElement('div');empty.className='tree-empty';empty.textContent='No linked records';wrap.appendChild(empty)}else{children.sort(function(a,b){return a.type.localeCompare(b.type)||a.label.localeCompare(b.label)});children.forEach(function(c){branch(c.id,wrap,ancestors.concat(id),depth+1)})}}}if(treeRoot&&lookup[treeRoot])branch(treeRoot,panel,[],0);else{var start=nodes.filter(function(n){return n.type==='system'});(start.length?start:nodes.slice(0,12)).forEach(function(n){branch(n.id,panel,[],0)})}}
function render(){
  var isTree=view==='tree',flat=view==='flatten'&&focus;el('tree').hidden=!isTree;el('world').hidden=!!flat;el('flat').hidden=!flat;el('flatten').disabled=!focus;el('explore').textContent=isTree?'Table cloud':'Explore tree';el('flatten').textContent=flat?'Table cloud':'Flatten';
  text('count',nodes.length+' items · '+edges.length+' relationships');text('view-title',flat?'Flattened view':'Infrastructure');
  text('status',data.missing.length?'Unavailable Core tables: '+data.missing.join(', '):'Core · '+tables.length+' tables');
  text('selection',selected&&lookup[selected]?lookup[selected].label:focus&&table(focus)?table(focus).title:'All tables');
  el('empty').hidden=nodes.length!==0;
  if(isTree){if(!treeRoot||!lookup[treeRoot]){treeRoot=selected||((groups.project||[])[0]||nodes[0]||{}).id;}drawTree()}else if(flat)flatten();else drawCloud();
}
var prior=load(),server=data.state||{};if(prior){treeRoot=lookup[prior.treeRoot]?prior.treeRoot:null;treeOpen=prior.treeOpen&&typeof prior.treeOpen==='object'?prior.treeOpen:{};focus=table(prior.focus)?prior.focus:null;selected=lookup[prior.selected]?prior.selected:null;view=['flatten','tree'].indexOf(prior.view)>=0?prior.view:'cloud';revision=typeof prior.revision==='number'?prior.revision:-1}
if(typeof server.revision==='number'&&server.revision!==revision){focus=table(server.focusTable)?server.focusTable:null;selected=lookup[server.selectedNode]?server.selectedNode:null;if(selected)focus=lookup[selected].type;view=['flatten','tree'].indexOf(server.view)>=0?server.view:'cloud';revision=server.revision}
el('overview').onclick=overview;el('explore').onclick=function(){if(view==='tree'){view='cloud'}else{treeRoot=selected||((groups.project||[])[0]||nodes[0]||{}).id;treeOpen={};if(treeRoot)treeOpen[treeRoot]=true;view='tree'}render();save()};el('flatten').onclick=function(){if(focus){view=view==='flatten'?'cloud':'flatten';render();save()}};
window.addEventListener('resize',fit);render();save();
var counter=el('refresh-count'),deadline=Date.now()+15000,timer=window.setInterval(function(){var remain=Math.max(0,Math.ceil((deadline-Date.now())/1000));counter.textContent=String(remain);if(remain===0){window.clearInterval(timer);save();window.setTimeout(function(){window.location.reload()},150)}},100);
}());
(function(){
var panel=document.getElementById('message-window'),current=null,busy=false,dismissed=null;
try{dismissed=sessionStorage.getItem('blacksheep-dashboard-dismissed-message')}catch(e){}
function show(m){
  if(!m||typeof m.id!=='string'){current=null;panel.hidden=true;return}
  if(m.id===dismissed){current=m.id;panel.hidden=true;return}
  if(m.id===current&&!panel.hidden)return;
  current=m.id;panel.dataset.status=m.status;
  document.getElementById('message-title').textContent=m.title;
  document.getElementById('message-status').textContent=m.status;
  document.getElementById('message-body').textContent=m.message;
  panel.hidden=false;
}
document.getElementById('message-close').onclick=function(){
  dismissed=current;panel.hidden=true;
  try{sessionStorage.setItem('blacksheep-dashboard-dismissed-message',dismissed||'')}catch(e){}
};
function poll(){
  if(busy||typeof fetch!=='function')return;busy=true;
  fetch(location.pathname+'?message=1',{cache:'no-store'}).then(function(r){
    if(!r.ok)throw new Error('Message request failed');return r.json();
  }).then(function(data){show(data.message);busy=false}).catch(function(){busy=false});
}
show(<?= json_encode(dashboardMessage(),JSON_HEX_TAG|JSON_HEX_AMP|JSON_HEX_APOS|JSON_HEX_QUOT|JSON_INVALID_UTF8_SUBSTITUTE) ?>);
window.setInterval(poll,1500);poll();
})();
</script>
</body></html>